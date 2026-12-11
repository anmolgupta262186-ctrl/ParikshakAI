"""Run with python -m parikshakai.pytest_ci from an environment containing pytest."""

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

from .planning import export_csv, make_plan, read_json, valid_seconds, write_json
from .runner import MODES, PLAN_ERRORS, Checkout, discover, execute, ingest


def _budget_options(command):
    budget = command.add_mutually_exclusive_group(required=True)
    budget.add_argument("--count", type=int)
    budget.add_argument("--seconds", type=float)
    command.add_argument("--mandatory", action="append", default=[], metavar="NODE_ID")
    command.add_argument("--default-seconds", type=float, default=1.0)
    command.add_argument("--history", type=Path, required=True)


def _run_options(command):
    command.add_argument("--mode", choices=MODES, required=True)
    command.add_argument("--record-only", action="store_true", help="leave final outcome ingestion to the ingest command")


def _plan(args, manifest, directory):
    start = perf_counter()
    plan = make_plan(manifest, args.history, count=args.count, seconds=args.seconds,
                     mandatory=args.mandatory, default_seconds=args.default_seconds)
    elapsed = perf_counter() - start
    write_json(directory / "plan.json", plan)
    export_csv(directory / "plan.csv", plan)
    write_json(directory / "planning.json", {"planning_seconds": elapsed})
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--repository", help="stable local name or owner/name for the target checkout")
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--timeout", type=float, default=600, help="wall-clock timeout in seconds per pytest invocation")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("discover", "plan", "execute", "ingest", "run"):
        command = commands.add_parser(action)
        command.add_argument("--output", type=Path, required=True)
        if action in ("plan", "run"):
            _budget_options(command)
        if action in ("execute", "run"):
            _run_options(command)
        if action == "plan":
            command.add_argument("--manifest", type=Path, required=True)
        if action == "execute":
            command.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            args.output.mkdir(parents=True, exist_ok=True)
            plan = _plan(args, read_json(args.manifest), args.output)
            print(plan["fingerprint"])
            return 0
        if args.command == "ingest":
            result = ingest(args.output)
        else:
            if not args.repository or not valid_seconds(args.timeout, positive=True):
                raise ValueError("repository identity and a positive finite timeout are required")
            checkout = Checkout(args.repo, args.repository, args.python)
            args.output.mkdir(parents=True, exist_ok=False)
            plan = manifest = reason = None
            if args.command in ("discover", "run"):
                try:
                    manifest = discover(checkout, args.output, args.timeout)
                except PLAN_ERRORS as error:
                    if args.command == "discover":
                        raise
                    reason = f"discovery failed: {error}"
                if args.command == "discover":
                    print(manifest["fingerprint"])
                    return 0
            try:
                if args.command == "execute":
                    plan = read_json(args.plan)
                    if not isinstance(plan, dict):
                        raise ValueError("expected a plan object")
                elif manifest is not None:
                    plan = _plan(args, manifest, args.output)
            except PLAN_ERRORS as error:
                reason = f"planning failed: {type(error).__name__}"
            result = execute(checkout, args.output, args.timeout, args.mode, plan=plan,
                             manifest=manifest, fallback_reason=reason, publish=not args.record_only)
    except PLAN_ERRORS as error:
        print(f"pytest integration: {error}", file=sys.stderr)
        return 125
    except KeyboardInterrupt:
        return 2
    print(json.dumps({key: result[key] for key in ("fingerprint", "exit_status", "eligible_count",
                     "selected_count", "deferred_count", "manifest_completed_count", "required_completed_count",
                     "wall_seconds", "fallback_reason")}))
    return result["exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
