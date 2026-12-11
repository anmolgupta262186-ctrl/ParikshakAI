"""Command line entry point for data preparation, modeling and scheduling."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .ingest import ingest, read_report
from .scheduling import ORDER_METHODS, CostBudget, CountBudget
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
    for name in ("features", "train", "evaluate"):
        command = commands.add_parser(name, help=f"M2 {name} workflow")
        command.add_argument("datasets", nargs="*", help="configured dataset keys (default: all)")
        command.add_argument("--output", type=Path, default=Path("data/m2"))
        if name == "train":
            command.add_argument("--max-trials", type=int, choices=range(1, 6), default=5)
    command = commands.add_parser("predict", help="score a feature CSV using a trusted local bundle")
    command.add_argument("--bundle", type=Path, required=True)
    command.add_argument("--features", type=Path, required=True)
    command.add_argument("--output", type=Path, required=True)
    command = commands.add_parser("schedule", help="select and order candidates from a pre-execution CSV")
    command.add_argument("--candidates", type=Path, required=True)
    budget = command.add_mutually_exclusive_group(required=True)
    budget.add_argument("--count-budget", type=int)
    budget.add_argument("--cost-budget", type=int, help="budget in integer estimated cost units")
    command.add_argument("--mandatory", type=int, action="append", default=[], help="required execution ID; repeatable")
    command.add_argument("--selection", choices=(*ORDER_METHODS, "knapsack", "greedy"))
    command.add_argument("--order", choices=ORDER_METHODS, default="probability", dest="ordering")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--output", type=Path, help="schedule JSON path; defaults to stdout")
    command = commands.add_parser("benchmark", help="replay frozen M2 holdouts and time synthetic schedulers")
    command.add_argument("datasets", nargs="*", help="configured dataset keys (default: all)")
    command.add_argument("--m2", type=Path, default=Path("data/m2"))
    command.add_argument("--output", type=Path, default=Path("data/m3"), help="new benchmark output directory")
    args = parser.parse_args(argv)

    try:
        if args.command == "schedule":
            from .scheduling.io import emit_schedule, read_candidates, schedule
            limit = CostBudget(args.cost_budget) if args.cost_budget is not None else CountBudget(args.count_budget)
            if args.output is not None and args.output.resolve() == args.candidates.resolve():
                raise ValueError("schedule output must differ from candidate input")
            result = schedule(
                read_candidates(args.candidates), limit, mandatory_ids=args.mandatory, selection_method=args.selection,
                order_method=args.ordering, seed=args.seed,
            )
            emit_schedule(result, args.output)
            return 0
        if args.command == "predict":
            from .experiments import predict
            print(f"predicted {predict(args.bundle, args.features, args.output)} records: {args.output}")
            return 0
        config = Config.read(args.config)
        names = list(dict.fromkeys(args.datasets)) or list(config.datasets)
        unknown = set(names) - config.datasets.keys()
        if unknown:
            raise ValueError(f"unknown dataset keys: {', '.join(sorted(unknown))}")
        if args.command == "benchmark":
            from .replay import benchmark
            benchmark(config, names, args.m2, args.output)
            print(f"retrospective observed-execution replay ({', '.join(names)}): {args.output}")
        elif args.command in {"features", "train", "evaluate"}:
            from .features import export_features, load_snapshot, digest
            for key in names:
                source = config.datasets[key]
                fetch(config.raw_dir, source)  # Verify pinned bytes, even when snapshot exists.
                snapshot = config.output_dir / f"{key}.sqlite3"
                output = args.output / key
                if args.command == "train" and (output / "selection.json").exists():
                    raise ValueError("decisions already frozen; choose a new --output directory")
                if args.command == "evaluate":
                    from .experiments import evaluate
                    rows, manifest = load_snapshot(snapshot, source)
                    manifest["features_sha256"] = digest(output / "features.csv")
                    report = evaluate(rows, manifest, output)
                    print(f"{key}: evaluated frozen {report['selected_strategy']}; {output}")
                else:
                    rows, manifest = export_features(snapshot, output, source)
                    if args.command == "train":
                        from .experiments import train
                        report = train(rows, manifest, output, args.max_trials)
                        print(f"{key}: selected {report['selected_strategy']}; decisions frozen at {output}")
                    else:
                        print(output / "features.csv")
        elif args.command == "audit":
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
