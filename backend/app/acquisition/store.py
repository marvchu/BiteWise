"""JSON file storage for contract records (deterministic, diff-friendly)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Type, TypeVar

from pydantic import BaseModel

from acquisition.contract import CONTRACT_VERSION

T = TypeVar("T", bound=BaseModel)

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "acquisition"


def write_records(path: Path, records: Iterable[BaseModel], *, kind: str, extra: dict | None = None) -> int:
    rows = sorted((r.model_dump(mode="json") for r in records), key=lambda r: (r.get("restaurant_id") or "", r["id"]))
    payload = {"contract_version": CONTRACT_VERSION, "kind": kind, "count": len(rows), **(extra or {}), "records": rows}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    tmp.replace(path)  # atomic on the same filesystem
    return len(rows)


def read_records(path: Path, model: Type[T]) -> list[T]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [model.model_validate(row) for row in payload.get("records", [])]
