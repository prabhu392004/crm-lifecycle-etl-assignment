import json
from pathlib import Path

def load_config(path="config/rules.json"):
    with open(Path(path), encoding="utf-8") as f:
        return json.load(f)
