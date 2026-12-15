"""Command-line interface for Resource Guard."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_config
from .runner import run_guarded


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="resource-guard", description="Common Resource Guard")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run a command under resource guard")
    run.add_argument("--project", default="unknown", help="Project name")
    run.add_argument("--task", default="unknown", help="Task ID")
    run.add_argument("--category", default="default", choices=["default", "build", "test", "witness", "heavy"], help="Operation category")
    run.add_argument("--timeout", type=int, default=None, help="Timeout in seconds")
    run.add_argument("--config", default=None, help="Path to JSON config")
    run.add_argument("--output-path", default="/", help="Filesystem path for disk/inode checks")
    run.add_argument("cmd", nargs=argparse.REMAINDER, help="Command after --")

    preflight = sub.add_parser("preflight", help="Run preflight checks only")
    preflight.add_argument("--config", default=None)
    preflight.add_argument("--output-path", default="/")
    preflight.add_argument("--json", action="store_true")

    version = sub.add_parser("version", help="Print version")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "version":
        from . import __version__, __policy_version__
        print(f"resource-guard {__version__} policy {__policy_version__}")
        return 0
    if args.command == "preflight":
        config = load_config(args.config)
        from .preflight import run_preflight
        from .cgroup import controller_available
        avail = [c for c in config.required_controllers if controller_available(c)]
        results = run_preflight(config, args.output_path, avail)
        if args.json:
            print(json.dumps([r.__dict__ for r in results], indent=2))
        else:
            for r in results:
                status = "OK" if r.ok else "FAIL"
                print(f"[{status}] {r.name}: {r.message}")
        return 0 if all(r.ok for r in results) else 2
    if args.command == "run":
        config = load_config(args.config)
        cmd = args.cmd
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            print("No command provided. Use -- before command.", file=sys.stderr)
            return 2
        return run_guarded(
            config=config,
            project=args.project,
            task=args.task,
            category=args.category,
            command=cmd,
            timeout=args.timeout,
            output_path=args.output_path,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
