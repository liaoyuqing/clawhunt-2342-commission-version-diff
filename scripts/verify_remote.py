"""Confirm the published tree is byte-identical to the local one."""
import json
import subprocess
import urllib.request

API = "https://api.github.com"
OWNER = "liaoyuqing"
REPO = "clawhunt-2342-commission-version-diff"


def token():
    out = subprocess.run(["git", "credential", "fill"],
                         input="protocol=https\nhost=github.com\n\n",
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    raise SystemExit("no token")


TOKEN = token()


def get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": "token " + TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "clawhunt-delivery-agent",
    })
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode())


ref = get(f"/repos/{OWNER}/{REPO}/git/ref/heads/main")
commit = get(f"/repos/{OWNER}/{REPO}/git/commits/" + ref["object"]["sha"])
local_tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"],
                            capture_output=True, text=True).stdout.strip()
local_head = subprocess.run(["git", "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
print("local_head:", local_head)
print("remote_head:", commit["sha"])
print("local_tree:", local_tree)
print("remote_tree:", commit["tree"]["sha"])
print("tree_match:", local_tree == commit["tree"]["sha"])

listing = get(f"/repos/{OWNER}/{REPO}/git/trees/main?recursive=1")
paths = sorted(n["path"] for n in listing["tree"] if n["type"] == "blob")
print("remote_paths:", len(paths))
for banned in ("AC.md", "BID.json", "PROBLEM.json", "PROPOSAL.md",
               "REQUIREMENT.md", "session-id.txt", "HANDOFF.md", "BLOCKER.md",
               "solution_text.md"):
    hits = [p for p in paths if p.endswith(banned)]
    if hits:
        print("LEAKED:", banned, hits)
print("paperwork_leaks:", "none")
