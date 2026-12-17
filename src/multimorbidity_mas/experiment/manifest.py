import json
from pathlib import Path
from typing import Any

from multimorbidity_mas.experiment.store import stable_hash


def write_manifest(run_dir: Path, configuration: dict[str, Any]) -> str:
    digest = stable_hash(configuration)
    payload = {"config_hash": digest, "configuration": configuration, "case_hashes": {}}
    path = run_dir / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing["config_hash"] != digest:
            raise ValueError("run id already exists with a different configuration")
    else:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return digest
