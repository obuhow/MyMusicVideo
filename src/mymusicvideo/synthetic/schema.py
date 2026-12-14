"""Dataset and fixture schemas for the synthetic dataset generator.

The schema deliberately separates:
- intended_properties: planned parameters of generation;
- observed_properties: actually measured properties of the produced file;
- ground_truth: mathematically defined expected data, independent of the
  researched algorithms.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any


class ValidationStatus(str, Enum):
    VALID = "VALID"
    INVALID = "INVALID"
    UNSUPPORTED = "UNSUPPORTED"
    EXPECTED_FAILURE = "EXPECTED_FAILURE"


SCHEMA_VERSION = 2
DATASET_ID = "synthetic-v2"


@dataclass
class ToolVersions:
    python: str
    ffmpeg: str | None = None
    ffprobe: str | None = None


@dataclass
class MediaFile:
    relative_path: str
    media_type: str  # video/audio/image/data
    role: str
    sha256: str | None = None
    size_bytes: int | None = None


@dataclass
class Fixture:
    schema_version: int
    dataset_id: str
    fixture_id: str
    family: str
    description: str
    seed: int
    generator_version: str
    generation_parameters: dict[str, Any]
    expected_properties: dict[str, Any]
    observed_properties: dict[str, Any]
    ground_truth: dict[str, Any]
    validation_status: str
    validation_errors: list[str]
    media_files: list[MediaFile]
    relative_paths: list[str]
    sha256: dict[str, str]
    size_bytes: dict[str, int]
    tool_versions: dict[str, Any]
    reproduction_parameters: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["media_files"] = [asdict(m) if isinstance(m, MediaFile) else m for m in self.media_files]
        return d


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_default))


def _default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Enum):
        return obj.value
    if hasattr(obj, "item"):
        return obj.item()
    raise TypeError(f"not serializable: {type(obj)}")


def safe_relative(path: Path, root: Path) -> str:
    """Return path relative to root; raise if it escapes root."""
    resolved = path.resolve()
    root_resolved = root.resolve()
    try:
        return str(resolved.relative_to(root_resolved))
    except ValueError as exc:
        raise ValueError(f"path escapes output directory: {path}") from exc
