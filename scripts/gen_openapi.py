import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yaml
from fastapi.testclient import TestClient
from app.main import app
spec = TestClient(app).get("/openapi.json").json()
with open("openapi.yaml", "w", encoding="utf-8", newline="\n") as f:
    yaml.safe_dump(spec, f, allow_unicode=True, sort_keys=False)
print("paths:", len(spec["paths"]), "lines:", sum(1 for _ in open("openapi.yaml", encoding="utf-8")))
