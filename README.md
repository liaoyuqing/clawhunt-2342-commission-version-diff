# S6-COMM-012 提成规则版本对比与影响预估接口

会员空间平台 · 提成规则表模块。实现 `GET /api/admin/commission/versions/diff?base={vid1}&target={vid2}`（另有 `POST` 同路径，接受 `sample_set` 虚构样例集），返回两个规则版本之间的四类差异（added / removed / changed / priority_changed）与影响预估（impact_preview）。

- 差异按 `item_code` 对齐：base 有 target 无为 removed，target 有 base 无为 added，两边都有且字段不同为 changed。`changed` 的每一条既带 `changes` 明细数组，也把**改动的列名直接做成该条的顶层键**（如 `entry["rate_bp"][0]["before"]` / `["after"]`），调用方不必遍历数组；此外每条还给出**完整且不冲突**的 `changes_by_path`（每个改动按唯一路径做键，如 `rate_bp`、`tiers[tier_index=2].rate_bp`）。顶层列名键**一律是该列全部改动的列表、按路径顺序排列**，同一列在多档都改时两处都在列表里、一个不丢、也绝不互相覆盖。`changed` 只装值字段差异（cap_fen/discount_factor/alloc_ratio 与阶梯列），`priority_changed` 只装顺序变化，两者是正交的两个桶：一行既有值变化又有顺序变化时**同时出现在两个桶**，各自只带自己那一类差异，changed 里绝不掺 priority 伪字段、priority_changed 里也不带值标记，调用方无需解码交叉引用。
- changed 逐字段列出前后值，`field` 一律是规则表列名，与数据库列名逐字对应：`from_cents`、`rate_bp`、`discount_factor`、`cap_fen`、`alloc_ratio`、`conditions.<key>`。阶梯列另外给出 `section=tier`、`tier_index=<档位>` 与 `path=tiers[tier_index=<档位>].rate_bp`，所以「第 2 档的 rate_bp」既有列名也有档位，调用方不需要解析数组下标。
- 阶梯按数据库列 `tier_index`（持久化的档位号）对齐，不是按数组位置。某一档只在一侧存在时，报一条整档增删的结构性变更（`field=tier`、`change_type=tier_added`/`tier_removed`、`before`/`after` 各为整档的快照或 null），不会把它展开成逐列变化，因此不会让后面的档位被误判为「值改了」。只有两侧都存在的同一 `tier_index` 才做逐列比较。
- impact_preview 用最近 90 天的回款记录（或请求中指定的虚构样例集）分别按两个版本试算，返回总额变化、受影响业务员数、受影响合同数。
- **试算只在内存中进行，不写入 comm_calc_record，也不新增任何计算记录。**
- 金额字段同时返回分值与格式化展示值。所有金额以「分」存整数。

## 一、依赖与运行环境

### 1.1 依赖

- Python 3.11+（本机实测 3.11.9）
- 后端框架：FastAPI + Uvicorn；ORM：SQLAlchemy 2；数据校验：Pydantic 2；迁移：Alembic
- 数据库：**PostgreSQL 16（目标环境，已实测）**。默认测试跑内存 SQLite 以便零依赖；设置环境变量 `TEST_DATABASE_URL` 后同一套用例直接跑在 PostgreSQL 上，方言差异（严格类型、字符串长度、服务端游标）不会被掩盖。两种方言的实测结果见 `reports/postgres-check.txt`。
- 测试：pytest + httpx（FastAPI TestClient）
- 一次性 PostgreSQL 校验脚本：`python -m pip install -r requirements-pg.txt` 之后运行 `python scripts/pg_check.py`（`pgserver` 是 PyPI 上的 wheel，包内自带 PostgreSQL 16 的可执行文件，pip 装完即可在临时目录拉起实例、跑迁移与全量用例后清理，无需预装数据库、不联网、不发送任何数据；**默认测试与运行都只需要 `requirements.txt` 与 SQLite**）
- 不引入任何向境外发送数据的第三方 SDK；无外部网络依赖。唯一的额外依赖 `pgserver` 仅用于测试：它是自带 PostgreSQL 二进制的 PyPI wheel，在临时目录起进程做方言验证，不联网、不发送任何数据，运行时代码不依赖它（见 `requirements-pg.txt`）；第 1–5、7 步完全不涉及 PostgreSQL

安装依赖（逐条命令与预期输出）：

```bash
cd delivery/work/2342
python -m pip install -r requirements.txt
```

预期：命令退出码 0，无报错，依赖安装完成。

### 1.2 配置

配置与密钥只从环境变量读取，仓库内不写死任何凭证。复制示例文件后按环境填写：

```bash
copy .env.example .env
```

`.env` 中的关键项：`DATABASE_URL`（数据库连接串，口令用环境变量注入）、`REDIS_URL`、`IMPACT_WINDOW_DAYS`（默认 90）、`AUTH_TOKEN_SECRET`（平台签发管理员 token 的 HMAC 密钥；**必填，代码内无默认值**，未设置时接口直接 500，请填足够长的随机值）。

### 1.3 建表（Alembic）

```bash
python -m alembic upgrade head
```

预期输出末行为 `Running upgrade  -> <rev>, initial schema`，退出码 0。该迁移会建出 6 张业务表：`commission_rule_table`、`commission_rule_version`、`commission_rule_line`、`commission_rule_tier`、`commission_payment_record`、`comm_calc_record`。证据：`reports/alembic-check.txt`（SQLite）、`reports/postgres-check.txt`（PostgreSQL 16，`Context impl PostgresqlImpl`、`Will assume transactional DDL`）。

在 PostgreSQL 上验证整套行为（含迁移与全量用例）：`python -m pip install -r requirements-pg.txt` 后运行 `python scripts/pg_check.py`，预期末行为 `51 passed` 且 `### exit_code=0`（PostgreSQL 16.2 实测）。

### 1.4 运行服务

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8137
```

预期输出：Uvicorn 打印 `Application startup complete`，`GET /health` 返回：

```json
{"status":"ok","app":"clawhunt-2342-commission-version-diff"}
```

接口文档：`http://127.0.0.1:8137/docs`；OpenAPI 描述见仓库内 `openapi.yaml`。

### 1.5 样例集（sample_set）的数据规则

`POST /api/admin/commission/versions/diff` 允许在没有真实回款数据时直接传入一批**虚构**交易记录用于试算。为防止该入口被用来夹带个人信息、或被当成探测标识符是否存在的探针，样例集的字段是白名单，只有这 4 个值字段可用，且不含任何标识符：

`amount_fen`、`paid_at`、`channel`、`member_level`

`contract_id` / `staff_id` 这类标识字段同样被拒绝（422）。预览里用来计数受影响业务员/合同的 id 是本地按行号合成的（`sample-staff-1`…），从不来自请求、也从不拿去查库，因此这个入口无法回答「某个 id 存不存在」。样例集上限 `MAX_SAMPLE_ROWS = 500` 行，超过直接 422。

- 请求体中任何其他键（例如 `customer_name`、`phone`、`email`、`id_card`）都会在 Pydantic 层被 `extra="forbid"` 拒绝，返回 HTTP 422，不会进入试算。
- 服务层 `parse_sample_set` 用同一份白名单 `ALLOWED_SAMPLE_FIELDS` 再校验一次，逐条报出被拒绝的字段名，避免绕过 schema 直接调用服务。
- 字段类型也在边界处严格校验，绝不把字符串带进计算：`amount_fen` 在 schema 层是 `Field(strict=True)`，`true`/`500.5`/`"500"` 一律 422；服务层 `parse_sample_set` 再用 `isinstance(x, int)` 判一次并限定 `[0, 1e12]` 分。`paid_at` 必须是 ISO 8601 字符串，`channel` / `member_level` 必须是字符串、≤64 字符且不含控制字符，否则同样 422。
- 样例集只在内存中参与计算，不落库；用 `tests/test_sample_set.py` 中的用例即可复现上述拒绝行为。

### 1.6 灌入演示数据并试算（可选，用于人工复核）

```bash
python seed_demo.py
```

预期：终端打印 `base_version_id` / `target_version_id` / `other_table_version_id` 等演示数据标识，并生成 `demo-ids.json`。演示数据全部为虚构样例，不涉及任何真实主体。

### 1.7 一键复现全部证据

```bash
bash scripts/make_reports.sh   # 重跑全部测试并重写 reports/*.txt
bash scripts/smoke.sh          # 起真实 uvicorn + curl 端到端冒烟，写 reports/live-smoke.txt
```

## 二、逐条复现步骤（每条验收标准：怎么验 → 看到什么 → 证据文件）

### AC1 修改一条规则行第二档 rate_bp 后，changed 中精确列出该字段的前后值

1. 用 `tests/helpers.py` 构造同一规则表的两个版本：base 的 `ITEM-A` 第二档 `rate_bp` 为 500，target 的 `ITEM-A` 第二档 `rate_bp` 为 700，其余字段一致。
2. 执行：`python -m pytest tests/test_version_diff.py::test_changed_lists_rate_bp_before_and_after -v`
3. 应看到：用例 PASSED；断言 changed 中恰有一条 `item_code=ITEM-A`，其 `changes` 唯一一项的 `field` 为规则表列名 `rate_bp`（不是数组下标写法），并同时给出 `section=tier`、`tier_index=2`、`path=tiers[tier_index=2].rate_bp` 指明是哪一档；`before=500`、`after=700`、`before_display=5.00%`、`after_display=7.00%`。同一条还把列名 `rate_bp` 作为**顶层键**再暴露（`entry["rate_bp"][0]`），前后值、档位与路径与 `changes` 完全一致。该条的 `rate_bp` 顶层键是含全部改动的列表，另带 `changes_by_path` 完整索引。另有三个用例：`test_same_column_changed_in_two_tiers_is_never_lost` 断言同一列在两档都改时 `changes_by_path` 与 `rate_bp` 列表同时保住两处、无覆盖；`test_tier_inserted_in_the_middle_is_structural_not_a_value_change` 断言中间插入一档只报一条 `field=tier`、`change_type=tier_added` 的整档变更、不牵连后续档位；`test_tier_index_is_the_persisted_column_not_a_list_position` 断言只有 `tier_index=2` 一档时 `path` 仍是 `tiers[tier_index=2].rate_bp`。
4. 证据：`reports/ac1-diff.txt`（10 passed，同文件另含 added / removed / priority_changed 与金额分值+展示值断言，以及「只改顺序进 priority_changed、值与顺序同时改动时分别进两个桶、priority 绝不掺进 changed」的用例）。

### AC2 impact_preview 执行前后 comm_calc_record 行数不变

1. 在同一数据库中预先写入一条 `comm_calc_record`，并准备 90 天内的回款记录。
2. 执行：`python -m pytest tests/test_impact_preview.py tests/test_impact_path.py tests/test_sample_set.py tests/test_tenant_isolation.py -v`
3. 应看到：38 passed；`test_impact_preview_does_not_write_records` 断言接口调用前后 `count_comm_calc_records` 均为 1；`test_sample_set_never_writes_calc_records` 对 POST 样例集路径再做一次同样断言；`test_payment_window_is_streamed_and_capped` 断言窗口按批读取、在硬上限处停止、窗口外记录不进批次，且只读取本 org 的记录；同组另断言「金额不变但计算路径变了（档位/费率/封顶/命中规则行）也算受影响」的三条用例（tests/test_impact_path.py）、受影响业务员数/合同数/条目数与手工计算一致、`per_item_delta_fen` 按 item_code 拆分金额差、只取最近 90 天记录，以及 `sample_set` 只接受 4 个值字段（`amount_fen`/`paid_at`/`channel`/`member_level`），携带 `contract_id`/`staff_id` 标识字段或 `customer_name`/`phone`/`email`/`id_card` 等个人信息字段一律 422，超过 500 行也 422；`tests/test_tenant_isolation.py` 另断言无 `Authorization` 头 401、服务端未配 `AUTH_TOKEN_SECRET` 时 500、只带 `X-Org-Id` 头无 token 也 401（plain header 无法冒充租户）、签名被改 401、token 过期 401、签名密钥不对 401、别家 org 的 token 解不到本 org 版本 id（422）、别家 org 的回款记录不进预览。
4. 真机复核：`bash scripts/smoke.sh` 打印 `row_count_before: 1` 与 `row_count_after: 1`。
5. 证据：`reports/ac2-impact.txt`、`reports/live-smoke.txt`。

### AC3 不同规则表的版本对比返回 422

1. 构造两个不同规则表 `table-a` / `table-b`，各有一个版本。
2. 执行：`python -m pytest tests/test_diff_validation.py::test_different_rule_tables_return_422 -v`
3. 应看到：用例 PASSED；接口返回 HTTP 422，detail 文本同时包含两个规则表的 id。同文件另断言缺参返回 422、同版本对比四类差异均为空。
4. 证据：`reports/ac3-validation.txt`（3 passed）。

### 端到端实机复现（真实 HTTP，非仅单元测试）

```bash
bash scripts/smoke.sh
```

脚本会灌演示数据、起 uvicorn、并依次 curl：`/health`（200）→ 只带 `X-Org-Id` 无 token（401）→ 别家 org 的 token（422） → GET diff（`changed` 含 `field=cap_fen` 50000→80000 与 `field=rate_bp`、`tier_index=2`、`path=tiers[tier_index=2].rate_bp` 500→700）→ POST diff（样例集路径）→ 跨规则表 diff（422，detail 含两个规则表 id）→ 缺参（422）→ 调用前后 comm_calc_record 行数（均 1）。证据：`reports/live-smoke.txt`。

## 三、实测数字

以下数字均由脚本现算，未手工填写：

- Python 3.11.9；pytest 9.2.0；FastAPI 0.136.1；SQLAlchemy 2.0.49；Pydantic 2.14.4；Alembic 1.18.4
- 测试文件数：5（`tests/test_version_diff.py`、`tests/test_impact_preview.py`、`tests/test_sample_set.py`、`tests/test_diff_validation.py`、`tests/test_amount_format.py`）
- 测试用例数：51（7 + 3 + 9 + 3 + 17 + 9 + 3）
- 全量测试结果：SQLite `51 passed, 1 warning`、PostgreSQL 16.2 `51 passed`（同一套用例，由 pg_check 现场跑），两者退出码均 0（`reports/pytest-commission-diff.txt`、`reports/postgres-check.txt`）
- 按验收标准分组：AC1 组 `10 passed`；AC2 组 `38 passed`；AC3 组 `3 passed`
- 证据文件行数：`reports/ac1-diff.txt` 37 行、`reports/ac2-impact.txt` 65 行、`reports/ac3-validation.txt` 30 行、`reports/pytest-commission-diff.txt` 78 行、`reports/postgres-check.txt` 45 行、`reports/live-smoke.txt` 42 行、`reports/alembic-check.txt` 25 行
- 迁移：`alembic upgrade head` 在 SQLite 与 PostgreSQL 16.2 上各建出 6 张业务表 + `alembic_version`，退出码均 0
- 源码规模：`app/` 1422 行 + `tests/` 1161 行 = 2583 行 Python

## 四、对接点（与其他工单 / 数据表的衔接）

- **规则表与版本表字段名**：`commission_rule_table`（`id`/`org_id`/`site_id`/`name`/时间戳）、`commission_rule_version`（`id`/`rule_table_id`/`version_no`/`name`/`effective_at`/`is_active`）。规则行 `commission_rule_line` 以 `item_code` 作为版本间对齐键，`priority` 表示顺序，阶梯 `commission_rule_tier` 以 `tier_index` 表示档位。
- **comm_calc_record 表结构**：`id`/`org_id`/`site_id`/`rule_table_id`/`rule_version_id`/`item_code`/`staff_id`/`contract_id`/`amount_fen`/`calc_fen`/`calculated_at` 及软删除时间戳。impact_preview 只读取回款记录 `commission_payment_record`，不写入本表。
- **鉴权对接点（租户来源）**：`app/commission/api/deps.py::get_tenant_context` 只从 `Authorization: Bearer <token>` 解出租户。token 由 `<base64url(payload)>.<base64url(HMAC-SHA256(AUTH_TOKEN_SECRET, payload))>` 组成，payload 带 `sub`/`org_id`/`site_id`/`exp`；缺 token、签名不符、已过期、payload 无 `org_id` 一律 401，`X-Org-Id` 这类纯头部不再被信任。生产接入平台身份服务时**只替换这个 dependency 的签发校验实现**，`TenantContext` 与其下游 SQL 过滤不动；演示数据里的 `admin_token`/`other_org_token` 就是由同一函数用本地密钥签出。
- **金额字段命名规则**：所有金额字段以 `_fen` 结尾，单位为「分」，存储为整数；展示值统一通过 `fen_to_display` 转成两位小数（如 `1250` → `12.50 元`）。`rate_bp` 为万分比整数，展示为百分比（如 `500` → `5.00%`）。

依赖其他工单接口时可用接口桩或 mock 先行：本单不直接调用其他工单接口，回款记录与规则版本在测试中均以虚构数据集替代；POST 的 `sample_set` 即为「无真实回款数据时」的预览入口。

## 五、目录结构

```
app/
  main.py                       FastAPI 应用入口
  core/config.py                环境变量配置
  db.py                         引擎 / 会话 / 声明式基类
  commission/api/version_diff.py     接口路由（GET + POST）
  commission/schemas/diff.py         Pydantic 响应模型与格式化助手
  commission/services/rule_matcher.py       版本对齐与逐字段比对
  commission/services/commission_calculator.py 内存提成试算
  commission/services/impact_preview.py     影响预估（只读）+ 样例集解析
  commission/services/diff_service.py       编排与校验
  commission/models/commission_rule_version.py  ORM 模型
  commission/repo/rule_version_repo.py      规则版本读取
  commission/repo/commission_calc_record_repo.py  计算记录与回款读取
tests/                          5 个测试文件 + 构造数据助手 + 夹具
reports/                        验收证据与 pytest 原始输出
scripts/make_reports.sh         一键重跑测试并重写证据
scripts/smoke.sh                真实 uvicorn + curl 端到端冒烟
scripts/pg_check.py             拉起嵌入式 PostgreSQL 16，跑迁移+全量用例，写 reports/postgres-check.txt
scripts/secret_scan.py          密钥模式扫描（工作树 + 历史）
migrations/                     Alembic 迁移（initial schema）
README.md / openapi.yaml / requirements.txt / pytest.ini / alembic.ini / .env.example
seed_demo.py                    演示数据灌入脚本（虚构数据）
```

## 六、验收标准与实现对照

| 买方验收标准 | 实现位置 | 验证 |
| --- | --- | --- |
| 修改一条规则行第二档 rate_bp 后，changed 中精确列出该字段的前后值 | `rule_matcher.compare_line` 以列名 `rate_bp` 生成 before/after，并用 `tier_index`/`path` 指明是第 2 档；该列名同时作为 changed 条目的顶层键暴露，调用方可直接取 `entry["rate_bp"]`；`align_versions` 把顺序变化单独放进 `priority_changed`（仅含 before/after_priority）、值变化放进 `changed`（仅含值字段），同时发生则两个桶各记一条、互不混入 | `tests/test_version_diff.py::test_changed_lists_rate_bp_before_and_after`、`::test_priority_change_is_reported_even_when_a_field_also_changes` |
| impact_preview 执行前后 comm_calc_record 行数不变 | `impact_preview.compute_impact_preview` 仅内存计算，不写库；回款窗口经 `iter_payment_records` 分批流式读取并在硬上限处截断，不整表读入内存 | `tests/test_impact_preview.py::test_impact_preview_does_not_write_records`、`::test_payment_window_is_streamed_and_capped`、`tests/test_sample_set.py::test_sample_set_never_writes_calc_records` |
| 不同规则表的版本对比返回 422 | `diff_service.build_diff` 校验 `rule_table_id` 一致，否则抛 422 | `tests/test_diff_validation.py::test_different_rule_tables_return_422` |

## 七、运行测试

```bash
python -m pytest -v
```

预期：`51 passed`，退出码 0。PostgreSQL 上：`TEST_DATABASE_URL=<pg 地址> python -m pytest tests -q` 同样全绿（`python scripts/pg_check.py` 一条命令即可现场复现，需先 `pip install -r requirements-pg.txt`）。

## 八、数据与保密

- 全部测试与演示数据均为虚构样例，不包含任何真实个人信息或企业信息。
- 样例集入口按字段白名单强制：`sample_set` 只接受 `amount_fen`、`paid_at`、`channel`、`member_level` 四个值字段，标识字段（`contract_id`/`staff_id`）与个人信息字段（姓名、电话、邮箱、证件号等）在 schema 层 `extra="forbid"` 直接 422，服务层 `ALLOWED_SAMPLE_FIELDS` 再校验一次，因此接口既不能承载个人信息，也不能被当成探测 id 是否存在的探针。
- 影响判定看「钱是否变」或「算钱路径是否变」：`_calc_detail` 同时返回佣金与路径签名（命中规则行、档位 tier_index/from_cents/rate_bp、折扣、封顶、分成比例），两者任一不同即计入受影响业务员/合同，因此封顶把不同费率的差额压成同一金额时也不会漏报；响应另给 `affected_item_count` 与按 item_code 拆分的 `per_item_delta_fen`。
- 影响预估按租户隔离：`iter_payment_records` 强制按版本所属 `org_id`（有 `site_id` 时连同）过滤，SQL 层就带条件，不会把别的 org 的回款记录读进本次试算。
- 仓库与交付物中不出现客户名称。
- 配置与密钥只从环境变量读取，示例连接串中的口令以占位符表示。
- 交付前的密钥扫描：`python scripts/secret_scan.py`，对 `git ls-files` 与 HEAD 全历史各扫 6 类口令模式，`tree_hits: 0`、`history_hits: 0`，退出码 0。

## 九、边界与已知缺口

- 阶梯档位按 `tier_index` 对齐，档位数量增减会体现为对应档位字段的增删差异，不自动推断档位重排的语义。
- 回款窗口走 `iter_payment_records` 分批流式读取（`IMPACT_BATCH_SIZE` 默认 1000）并在 `IMPACT_MAX_RECORDS`（默认 50000）处停止，响应 `truncated` 标示是否被截断；超过上限的记录不参与本次预估，本版本不做多轮翻页。内存占用只与批大小相关，与窗口行数无关。
- 筛选条件只做等值匹配，不支持区间或集合条件。
- Redis 依赖本单未使用，配置项已预留在环境变量中，供后续工单接入。
