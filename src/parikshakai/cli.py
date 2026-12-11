"""Command line entry point for data preparation, modeling and scheduling."""

import argparse
import json
import sqlite3
import sys
import tomllib
from dataclasses import replace
from pathlib import Path

from .ingest import ingest, read_report
from .scheduling import ORDER_METHODS, CostBudget, CountBudget
from .sources import Config, fetch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parikshakai")
    parser.add_argument("--config", type=Path, default=Path("config/abb.toml"))
    parser.add_argument("--snapshot-dir", type=Path, help="override the configured SQLite snapshot directory")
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
        if name in {"train", "evaluate"}:
            command.add_argument("--features-from", type=Path, help="read a separate verified feature export")
            command.add_argument("--track", action="store_true", help="record strategy runs in local MLflow")
            command.add_argument("--tracking-uri", help="local MLflow URI (implies --track)")
        if name == "train":
            training = command.add_mutually_exclusive_group()
            training.add_argument("--max-trials", type=int, choices=range(1, 6), default=5)
            training.add_argument("--frozen-recipe", type=Path, help="refit one pinned XGBoost configuration without tuning")
        if name == "evaluate":
            command.add_argument("--trained-from", type=Path, help="read separate frozen selection and model bundles")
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
    command.add_argument("--trained-from", type=Path)
    command.add_argument("--features-from", type=Path)
    command.add_argument("--output", type=Path, default=Path("data/m3"), help="new benchmark output directory")
    command = commands.add_parser("tracking", help="initialize, import and verify local MLflow records")
    command.add_argument("--tracking-uri", help="SQLite or loopback MLflow URI")
    tracking = command.add_subparsers(dest="tracking_command", required=True)
    for action in ("init", "import", "verify"):
        command = tracking.add_parser(action)
        command.add_argument("datasets", nargs="*", help="configured dataset keys (default: all)")
        if action != "init":
            command.add_argument("--m2", type=Path, default=Path("data/m2"))
        if action == "import":
            command.add_argument("--m3", type=Path, default=Path("data/m3"))
    from .monitoring import commands as adaptive

    adaptive.arguments(commands)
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
        if args.snapshot_dir is not None:
            config = replace(config, output_dir=args.snapshot_dir.resolve())
        names = list(dict.fromkeys(args.datasets)) or list(config.datasets)
        unknown = set(names) - config.datasets.keys()
        if unknown:
            raise ValueError(f"unknown dataset keys: {', '.join(sorted(unknown))}")
        if args.command == "tracking":
            _tracking(args, config, names)
        elif args.command == "adaptive":
            adaptive.run(args, config, names)
        elif args.command == "benchmark":
            from .replay import benchmark
            benchmark(config, names, args.m2, args.output, trained=args.trained_from, features=args.features_from)
            print(f"retrospective observed-execution replay ({', '.join(names)}): {args.output}")
        elif args.command in {"features", "train", "evaluate"}:
            from .features import export_features, load_snapshot, digest, read_feature_export
            tracker = None
            if getattr(args, "track", False) or getattr(args, "tracking_uri", None):
                from .tracking import TrackingStore
                tracker = TrackingStore(args.tracking_uri)
            recipes = {}
            recipe_path = getattr(args, "frozen_recipe", None)
            if recipe_path is not None:
                recipes = tomllib.loads(recipe_path.read_text())["datasets"]
            for key in names:
                source = config.datasets[key]
                fetch(config.raw_dir, source)  # Verify pinned bytes, even when snapshot exists.
                snapshot = config.output_dir / f"{key}.sqlite3"
                output = args.output / key
                feature_root = getattr(args, "features_from", None)
                features = output if feature_root is None else feature_root / key
                if args.command == "train" and (output / "selection.json").exists():
                    raise ValueError("decisions already frozen; choose a new --output directory")
                if args.command == "evaluate":
                    from .experiments import evaluate
                    trained = output if args.trained_from is None else args.trained_from / key
                    if feature_root is None:
                        rows, manifest = load_snapshot(snapshot, source)
                        manifest["features_sha256"] = digest(features / "features.csv")
                    else:
                        rows, manifest = read_feature_export(snapshot, features, source)
                    report = evaluate(rows, manifest, output, trained=trained)
                    if tracker is not None:
                        tracker.log_evaluation(trained, output, features / "feature_manifest.json")
                    print(f"{key}: evaluated frozen {report['selected_strategy']}; {output}")
                else:
                    if feature_root is None:
                        rows, manifest = export_features(snapshot, output, source)
                    else:
                        rows, manifest = read_feature_export(snapshot, features, source)
                    if args.command == "train":
                        from .experiments import train
                        report = train(rows, manifest, output, args.max_trials,
                                       frozen_recipe=recipes[key] if recipe_path is not None else None)
                        if tracker is not None:
                            tracker.log_training(report, output, features / "feature_manifest.json")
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


def _tracking(args, config, datasets):
    from .registry import register_historical, verify_registered
    from .tracking import TrackingStore, import_historical

    store = TrackingStore(args.tracking_uri)
    if args.tracking_command == "init":
        result = {dataset: store.ensure_experiment(dataset) for dataset in datasets}
    elif args.tracking_command == "import":
        runs = import_historical(store, config, datasets, args.m2, args.m3)
        result = {
            dataset: {"runs": runs[dataset], "aliases": register_historical(store, dataset, args.m2 / dataset, runs[dataset])}
            for dataset in datasets
        }
    else:
        result = verify_registered(store, config, datasets, args.m2)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
