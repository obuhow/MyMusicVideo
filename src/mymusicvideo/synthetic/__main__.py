"""CLI for synthetic dataset generation and validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import generate, validation


def cmd_generate(args: argparse.Namespace) -> int:
    out = Path(args.output)
    # safety: prevent path traversal? output resolved
    try:
        fixtures = generate.generate(
            out, family=args.family, seed=args.seed, profile=args.profile, fixture=args.fixture
        )
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"generated {len(fixtures)} fixtures -> {out}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    inp = Path(args.input)
    manifest_path = inp / "manifest.json"
    if not manifest_path.exists():
        print("manifest.json not found", file=sys.stderr)
        return 1
    import json

    data = json.loads(manifest_path.read_text())
    errors = 0
    for fx in data.get("fixtures", []):
        for rel in fx.get("relative_paths", []):
            p = inp / rel
            if not validation.check_path_inside(p, inp):
                print(f"path escapes input: {rel}", file=sys.stderr)
                errors += 1
                continue
            if not p.exists():
                print(f"missing file: {rel}", file=sys.stderr)
                errors += 1
    # status summary
    from collections import Counter

    c = Counter(fx.get("validation_status") for fx in data.get("fixtures", []))
    print("statuses:", dict(c))
    return 1 if errors else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mymusicvideo.synthetic")
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    choices = ["timeline", "audio", "performance", "all", "f", "a", "p"]
    g.add_argument("--family", default="timeline", choices=choices)
    g.add_argument("--output", required=True)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--fixture", default=None)
    g.add_argument("--profile", default="smoke", choices=["smoke", "full"])
    g.set_defaults(func=cmd_generate)

    v = sub.add_parser("validate")
    v.add_argument("--input", required=True)
    v.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
