"""Command line entry point for reproducible dataset preparation."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .ingest import ingest, read_report
from .sources import Config, fetch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parikshakai")
    parser.add_argument("--config", type=Path, default=Path("config/abb.toml"))
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("fetch", "download or verify pinned inputs"),
        ("ingest", "validate inputs and rebuild SQLite snapshots"),
        ("audit", "emit machine-readable quality and quarantine reports"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("datasets", nargs="*", help="configured dataset keys (default: all)")
    args = parser.parse_args(argv)

    try:
        config = Config.read(args.config)
        names = list(dict.fromkeys(args.datasets)) or list(config.datasets)
        unknown = set(names) - config.datasets.keys()
        if unknown:
            raise ValueError(f"unknown dataset keys: {', '.join(sorted(unknown))}")
        if args.command == "audit":
            reports = {
                key: read_report(config.output_dir / f"{key}.sqlite3") for key in names
            }
            print(json.dumps(reports, indent=2, sort_keys=True))
        else:
            operation = fetch if args.command == "fetch" else ingest
            argument = config.raw_dir if args.command == "fetch" else config
            for key in names:
                print(operation(argument, config.datasets[key]))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f"parikshakai: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
