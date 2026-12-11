"""Explicit local entry points for M7 workflows."""

import json
from pathlib import Path

from .policy import Policy


def arguments(commands):
    adaptive = commands.add_parser("adaptive", help="monitor and evaluate adaptive policies locally")
    adaptive.add_argument("--tracking-uri", help="local SQLite MLflow URI")
    adaptive.add_argument("--database", type=Path, default=Path("data/app/schedules.db"))
    adaptive.add_argument("--namespace", required=True, help="isolated registry and audit namespace")
    subcommands = adaptive.add_subparsers(dest="adaptive_command", required=True)
    replay = subcommands.add_parser("replay", help="run the chronological exploratory replay")
    replay.add_argument("datasets", nargs="*")
    replay.add_argument("--m2", type=Path, default=Path("data/m2"))
    replay.add_argument("--recipe", type=Path, default=Path("config/m4-reproduction.toml"))
    replay.add_argument("--policy", type=Path, default=Path("config/m7.toml"))
    replay.add_argument("--output", type=Path, required=True, help="new ignored output directory")
    replay.add_argument("--promotion", choices=("review", "automatic", "dry-run"), default="review",
                        help="automatic uses frozen rules in the isolated replay registry")
    lifecycle = subcommands.add_parser("lifecycle", help="initialize, verify, promote, reconcile or roll back")
    lifecycle.add_argument("action", choices=("init", "active", "promote", "reconcile", "rollback"))
    lifecycle.add_argument("datasets", nargs=1)
    lifecycle.add_argument("--strategy", choices=("local", "periodic", "triggered"), default="local")
    lifecycle.add_argument("--version")
    lifecycle.add_argument("--reason", default="")
    lifecycle.add_argument("--approve", action="store_true")


def run(args, config, datasets):
    from mlflow.exceptions import MlflowException

    from ..tracking import TrackingStore, tracking_uri
    from .lifecycle import ACTIVE, LOCAL, Lifecycle, identity
    from .store import AdaptiveStore

    uri = tracking_uri(args.tracking_uri)
    if not uri.startswith("sqlite:///") or not Path(uri.removeprefix("sqlite:///")).is_file():
        raise ValueError("adaptive workflows require the existing local historical MLflow SQLite database")
    store = AdaptiveStore(args.database)
    tracking = TrackingStore(uri)
    try:
        if args.adaptive_command == "replay":
            from .replay import run_dataset

            policy = Policy.read(args.policy)
            for dataset in datasets:
                identity(dataset, args.namespace, "periodic")
            output = args.output.resolve()
            # Replays must never publish into an existing frozen or adaptive output tree.
            allowed = [Path(name).resolve() for name in ("data", "artifacts")]
            if (not any(root in output.parents for root in allowed)
                    or any(protected.resolve() in (output, *output.parents)
                           for protected in (args.m2, config.raw_dir, config.output_dir,
                                             Path("data/m3"), Path("data/m4-reproduction")))):
                raise ValueError("choose a new output under ignored data/ or artifacts/ outside frozen inputs")
            output.mkdir(parents=True, exist_ok=False)
            result = {dataset: run_dataset(config, dataset, args.m2, args.recipe, output / dataset,
                                            args.namespace, policy, tracking, store, args.promotion)
                      for dataset in datasets}
        else:
            lifecycle = Lifecycle(tracking, store, datasets[0], args.namespace, args.strategy, LOCAL)
            action = args.action
            if action == "init" and args.strategy != "local":
                raise ValueError("replay champions are initialized by the replay command")
            if action in {"promote", "rollback"}:
                if not args.version or not args.version.isdecimal() or not args.approve or not args.reason.strip():
                    raise ValueError("supply --version, --approve and a nonempty --reason")
                if action == "promote":
                    lifecycle.promote(args.version, args.reason, approved=True)
                else:
                    lifecycle.rollback(args.version, args.reason)
            if action == "reconcile":
                lifecycle.reconcile()
            version, bundle = lifecycle.initialize() if action == "init" else lifecycle.active()
            result = {"name": lifecycle.name, "alias": ACTIVE, "version": version.version, "strategy": bundle.strategy}
    except MlflowException as error:
        raise ValueError(f"adaptive MLflow operation failed: {error}") from error
    print(json.dumps(result, indent=2, sort_keys=True))
