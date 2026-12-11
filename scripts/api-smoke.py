"""Exercise and time the local API using a real ephemeral loopback server."""

import json
import math
import socket
from dataclasses import replace
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter_ns, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from parikshakai.api.app import create_app
from parikshakai.api.config import Settings
from parikshakai.scheduling import Candidate, CostBudget, CountBudget
from parikshakai.scheduling.io import schedule

import uvicorn


def http(base, path, body=None, expected=200, method=None):
    encoded = json.dumps(body).encode() if body is not None else None
    request = Request(base + path, data=encoded, method=method,
                      headers={"Content-Type": "application/json"} if encoded is not None else {})
    try:
        response = urlopen(request, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        data = response.read()
        assert response.status == expected, (path, response.status, data[:200])
        return json.loads(data) if response.headers.get_content_type() == "application/json" else data


def timed(fn, samples=40):
    elapsed = []
    for _ in range(samples):
        start = perf_counter_ns()
        fn()
        elapsed.append((perf_counter_ns() - start) / 1e6)
    return {"samples": samples, "median_ms": round(median(elapsed), 4),
            "p95_ms": round(sorted(elapsed)[math.ceil(0.95 * samples) - 1], 4)}


def exercise(base):
    def get(path, expected=200):
        return http(base, path, expected=expected)

    assert get("/health/live")["status"] == "alive"
    start = perf_counter_ns()
    assert get("/health/ready")["status"] == "ready"
    readiness_ms = (perf_counter_ns() - start) / 1e6
    datasets = get("/datasets")
    dataset = "paintcontrol"
    path = f"/datasets/{dataset}"
    first = get(f"{path}/cycles?limit=1")["items"][0]
    historical = {"mode": "historical", "dataset": dataset, "cycle": first["cycle"], "strategy": "smoothed",
                  "budget": {"kind": "count", "limit": 10}}
    replay_candidates = [
        Candidate(**candidate) for candidate in
        get(f"{path}/cycles/{first['cycle']}/candidates?strategy=smoothed&limit=200")["items"]
    ]
    assert len(replay_candidates) == first["candidate_count"]
    candidates = [Candidate(index, f"case-{index}", (index % 101) / 100, index % 10 + 1)
                  for index in range(1, 201)]
    custom = {"mode": "custom", "budget": {"kind": "cost", "limit": 300},
              "ordering_method": "ratio", "selection_method": "knapsack",
              "candidates": [
                  {"execution_id": item.execution_id, "test_case_id": item.test_case_id,
                   "estimated_cost": item.estimated_cost, "probability": item.probability} for item in candidates
              ]}
    replay = http(base, "/schedules", historical)
    assert replay["evaluation"]["scope"] == "retrospective observed executions"
    assert len(replay["selected"]) == 10 and replay["budget_used"] == 10
    custom_result = http(base, "/schedules", {**custom, "save": True})
    assert custom_result["evaluation"] is None and custom_result["budget_used"] <= 300
    saved_path = f"/schedules/{custom_result['id']}"
    assert get(saved_path) == custom_result
    assert get(saved_path + "/export?format=csv").startswith(b"status,rank,execution_id")
    http(base, saved_path, expected=204, method="DELETE")
    assert get(saved_path, expected=404)["error"]["code"] == "schedule_not_found"
    impossible = {**historical, "budget": {"kind": "count", "limit": 0},
                  "mandatory_ids": [replay_candidates[0].execution_id]}
    assert http(base, "/schedules", impossible, expected=409)["error"]["code"] == "infeasible_budget"

    historical_runs = sum(row["historical_runs"] for row in get("/tracking/experiments"))
    versions = [version for row in datasets for version in get(f"/registry/{row['key']}/versions")]
    for row in datasets:
        assert get(f"/registry/{row['key']}/aliases/validation-selected")["tags"]["bundle_sha256"]
    assert historical_runs == 14 and len(versions) == 4
    lineage = get("/lineage/pipeline")
    assert len(lineage["stages"]) == 5 and all(stage["recorded"] for stage in lineage["stages"])
    assert lineage["reproduction"]
    return {
        "cold_readiness_ms": round(readiness_ms, 2),
        "historical_candidates": len(replay_candidates),
        "custom_candidates": len(candidates),
        "http": {
            "dataset_list": timed(lambda: get("/datasets")),
            "model_metrics": timed(lambda: get(f"{path}/models")),
            "benchmark_cycle_page": timed(lambda: get(f"{path}/benchmarks/cycles?limit=50")),
            "historical_schedule": timed(lambda: http(base, "/schedules", historical)),
            "custom_cost_schedule": timed(lambda: http(base, "/schedules", custom)),
        },
        "direct_scheduler": {
            "historical_schedule": timed(lambda: schedule(
                replay_candidates, CountBudget(10), mandatory_ids=[], selection_method=None,
                order_method="probability", seed=0,
            )),
            "custom_cost_schedule": timed(lambda: schedule(
                candidates, CostBudget(300), mandatory_ids=[], selection_method="knapsack",
                order_method="ratio", seed=0,
            )),
        },
    }


def main():
    with TemporaryDirectory(prefix="parikshakai-api-") as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = replace(Settings.from_env(), database=Path(directory) / "app.db")
        server = uvicorn.Server(uvicorn.Config(create_app(config), log_level="error", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("API server stopped during startup")
                sleep(0.01)
            else:
                raise RuntimeError("API server startup timed out")
            print(json.dumps(exercise(f"http://127.0.0.1:{port}/api/v1"), indent=2))
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
