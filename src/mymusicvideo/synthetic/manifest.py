"""Manifest generation for synthetic datasets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import schema, validation


def tool_versions() -> dict[str, Any]:
    import sys

    return {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "ffmpeg": validation.tool_version("ffmpeg"),
        "ffprobe": validation.tool_version("ffprobe"),
    }


def build_manifest(
    dataset_dir: Path, fixtures: list[dict[str, Any]], dataset_id: str = "synthetic-v1"
) -> dict[str, Any]:
    media_list = []
    for fx in fixtures:
        for rel in fx.get("relative_paths", []):
            dataset_dir / rel
            media_list.append(
                {
                    "fixture_id": fx["fixture_id"],
                    "relative_path": rel,
                    "sha256": fx["sha256"].get(rel) if isinstance(fx["sha256"], dict) else None,
                    "size_bytes": fx["size_bytes"].get(rel)
                    if isinstance(fx["size_bytes"], dict)
                    else None,
                }
            )
    return {
        "schema_version": schema.SCHEMA_VERSION,
        "dataset_id": dataset_id,
        "description": "Synthetic media dataset for MyMusicVideo experiments (R1-T4).",
        "fixtures": fixtures,
        "media_index": media_list,
        "tool_versions": tool_versions(),
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    schema.write_json(path, manifest)


def sanitize_path(p: Path) -> str:
    return p.as_posix()
