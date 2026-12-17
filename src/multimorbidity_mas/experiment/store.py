import hashlib
import json
import threading
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from .trace import TraceRecord

T = TypeVar("T", bound=BaseModel)


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


class RunStore:
    def __init__(self, root: Path, run_id: str):
        self.run_id = run_id
        self.run_dir = root / run_id
        self.artifacts = self.run_dir / "artifacts"
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.trace_path = self.run_dir / "trace.jsonl"
        self.manifest_path = self.run_dir / "manifest.json"
        self._write_lock = threading.Lock()

    def artifact_path(self, case_id: str, *parts: str) -> Path:
        return self.artifacts.joinpath(case_id, *parts)

    def load(self, path: Path, model: type[T]) -> T | None:
        if not path.exists():
            return None
        return model.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, path: Path, value: BaseModel) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(value.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)

    def append_trace(self, record: BaseModel) -> None:
        with self._write_lock:
            with self.trace_path.open("a", encoding="utf-8") as handle:
                handle.write(record.model_dump_json() + "\n")

    def bind_case(self, case: BaseModel) -> str:
        case_id = getattr(case, "case_id")
        digest = stable_hash(case.model_dump(mode="json"))
        with self._write_lock:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            existing = manifest["case_hashes"].get(case_id)
            if existing is not None and existing != digest:
                raise ValueError(f"case content changed for existing run: {case_id}")
            if existing is None:
                manifest["case_hashes"][case_id] = digest
                temporary = self.manifest_path.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                temporary.replace(self.manifest_path)
        return digest
