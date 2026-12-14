"""Reproducible synthetic media dataset generators for MyMusicVideo.

This package creates deterministic audio/video fixtures with mathematically
defined ground truth for future experiments (EXP-001..EXP-003). It does not
implement the researched synchronization/alignment algorithms.
"""

from __future__ import annotations

SCHEMA_VERSION = 2
DATASET_ID = "synthetic-v2"
GENERATOR_VERSION = "0.2.0"

__all__ = ["SCHEMA_VERSION", "DATASET_ID", "GENERATOR_VERSION"]
