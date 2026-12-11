import asyncio
import csv
import io
import json
from dataclasses import asdict
from urllib.parse import unquote, urlsplit

import pytest

from parikshakai.api.app import create_app
from parikshakai.api.config import MAX_BODY, MAX_CANDIDATES, Settings
from parikshakai.features import digest, write_json
from parikshakai.m3_inputs import load_holdout
from parikshakai.replay import benchmark_dataset
from parikshakai.tracking import HISTORICAL, TrackingStore
from test_replay_inputs import artifacts


def request(app, url, method="GET", data=None, headers=None, chunks=None):
    parts = urlsplit(url)
    allowed_headers = {"host": "127.0.0.1:8000"}
    if data is not None or chunks is not None:
        allowed_headers["content-type"] = "application/json"
    allowed_headers.update(headers or {})
    payloads = list(chunks or [json.dumps(data).encode() if data is not None else b""])
    scope = {
        "type": "http", "method": method, "path": unquote(parts.path), "query_string": parts.query.encode(),
        "headers": [(key.encode(), value.encode()) for key, value in allowed_headers.items()],
        "scheme": "http", "root_path": "", "http_version": "1.1",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
    }
    messages = []

    async def exchange():
        complete = asyncio.Event()

        async def receive():
            if payloads:
                return {"type": "http.request", "body": payloads.pop(0), "more_body": bool(payloads)}
            await complete.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                complete.set()

        await asyncio.wait_for(app(scope, receive, send), timeout=10)

    asyncio.run(exchange())
    first, *rest = messages
    headers = dict(first["headers"])
    body = b"".join(message.get("body", b"") for message in rest)
    if headers.get(b"content-type") == b"application/json":
        body = json.loads(body)
    return first["status"], headers, body


@pytest.fixture
def settings(artifacts, tmp_path):
    config, m2, directory = artifacts
    config_path = tmp_path / "abb.toml"
    source = asdict(config.datasets["fixture"])
    config_path.write_text(
        'raw_dir = "raw"\noutput_dir = "normalized"\n[split]\ntrain_percent = 50\nvalidation_percent = 25\n'
        '[datasets.fixture]\n' + "\n".join(f"{key} = {json.dumps(value)}"
                                           for key, value in source.items() if key != "key")
    )
    selection_path = directory / "selection.json"
    selection = json.loads(selection_path.read_text())
    report_path = directory / "holdout_report.json"
    report = json.loads(report_path.read_text())
    for key, model in selection["models"].items():
        model["validation_selection"] = {"average_precision": 0.7}
        metadata_path = directory / key / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["validation_metrics"] = model["validation_selection"]
        write_json(metadata_path, metadata)
        report["models"][key]["metrics"] = {"average_precision": 0.6}
    selection.update(validation_calibration={}, validation_selection=selection["manifest"]["splits"]["validation"])
    write_json(selection_path, selection)
    report["selection_sha256"] = digest(selection_path)
    write_json(report_path, report)
    m3 = tmp_path / "m3"
    m3.mkdir()
    benchmark_dataset(load_holdout(config, "fixture", m2), m3 / "fixture")
    return Settings(config=config_path, m2=m2, m3=m3, pipeline=tmp_path,
                    reproduction=tmp_path / "comparison.json", database=tmp_path / "app.db",
                    tracking_uri=f"sqlite:///{tmp_path / 'tracking.db'}")


@pytest.fixture
def app(settings):
    return create_app(settings)


def get(app, path):
    return request(app, "/api/v1" + path)


def post(app, data, path="/schedules"):
    return request(app, "/api/v1" + path, "POST", data)


def replay(**overrides):
    return {"mode": "historical", "dataset": "fixture", "cycle": 4, "strategy": "smoothed",
            "budget": {"kind": "count", "limit": 1}, **overrides}


def custom(**overrides):
    return {
        "mode": "custom", "budget": {"kind": "cost", "limit": 5},
        "candidates": [
            {"execution_id": 1, "test_case_id": "=A1", "probability": 0.9, "estimated_cost": 5},
            {"execution_id": 2, "test_case_id": "two", "probability": 0.6, "estimated_cost": 3},
            {"execution_id": 3, "test_case_id": "three", "probability": 0.5, "estimated_cost": 2},
        ], **overrides,
    }


def test_health_datasets_metrics_and_pagination(app):
    assert get(app, "/health/live")[2] == {"status": "alive"}
    assert get(app, "/health/ready")[0] == 200
    assert get(app, "/datasets")[2][0]["executions"] == 7
    assert get(app, "/datasets/fixture/partitions")[2]["partitions"]["holdout"]["first_cycle"] == 4
    assert get(app, "/datasets/fixture/provenance")[2]["source"]["published_records"] == 7
    assert len(get(app, "/features")[2]["features"]) == 13
    models = get(app, "/datasets/fixture/models")[2]
    assert len(models["strategies"]) == 7
    assert models["strategies"][0]["validation"]["average_precision"] == 0.7
    assert models["strategies"][0]["holdout"]["average_precision"] == 0.6
    url = "/datasets/fixture/benchmarks/cycles?strategy=smoothed&limit=1"
    first, second = (get(app, url + f"&offset={index}")[2] for index in range(2))
    assert first["total"] == second["total"] == 10
    assert first["items"][0]["budget_percent"] < second["items"][0]["budget_percent"]
    assert get(app, "/datasets/fixture/benchmarks")[2]["cohort"]["failures"] == 2


def test_replay_and_required_candidates(app):
    assert get(app, "/datasets/fixture/cycles")[2]["items"] == [{"cycle": 4, "candidate_count": 3}]
    candidates = get(app, "/datasets/fixture/cycles/4/candidates?strategy=smoothed&limit=2")[2]
    assert candidates["total"] == 3
    assert set(candidates["items"][0]) == {"execution_id", "test_case_id", "probability", "estimated_cost"}
    code, _, result = post(app, replay(mandatory_ids=[7]))
    assert code == 200
    assert [candidate["execution_id"] for candidate in result["selected"]] == [7]
    assert len(result["unselected"]) == 2
    assert result["budget_utilization"] == 1 and result["expected_failing_executions"] == 0.5
    assert result["evaluation"]["detected_failures"] == 1
    assert result["evaluation"]["observed_verdicts"] == {"5": 0, "6": 1, "7": 1}
    assert len(result["fingerprints"]["bundle_sha256"]) == 64
    for body, required in ((replay(mandatory_ids=[6, 7]), 2), (custom(mandatory_ids=[1, 2]), 8)):
        code, _, result = post(app, body)
        assert code == 409 and result["error"]["details"]["required"] == required
    assert post(app, replay(mandatory_ids=[100]))[0] == 422
    assert post(app, replay(cycle=3))[0] == 404
    assert post(app, replay(strategy="unknown"))[0] == 404


def test_custom_and_exports(app):
    code, _, result = post(app, custom(ordering_method="shortest"))
    assert code == 200 and result["evaluation"] is None
    assert [item["execution_id"] for item in result["selected"]] == [3, 2]
    assert result["budget_used"] == 5 and result["expected_failing_executions"] == 1.1
    _, headers, payload = post(app, custom(), "/schedules/export?format=csv")
    assert headers[b"content-disposition"] == b'attachment; filename="schedule.csv"'
    assert list(csv.DictReader(io.StringIO(payload.decode())))[-1]["test_case_id"] == "'=A1"
    assert post(app, custom(), "/schedules/export?format=json")[2]["selected"] == result["selected"][::-1]


@pytest.mark.parametrize("bad", [
    {"mode": "custom", "candidates": [], "budget": {"kind": "count", "limit": 1}},
    replay(budget={"kind": "cost", "limit": 3}),
    replay(budget={"kind": "count", "limit": True}),
    replay(mandatory_ids=[5, 5]),
    replay(ordering_method="ratio"),
    custom(candidates=[{"execution_id": 1, "test_case_id": "case", "probability": 1.1}]),
    custom(candidates=[{"execution_id": 1, "test_case_id": "case", "probability": 0.1}]),
    custom(candidates=[{"execution_id": 1, "test_case_id": "case", "probability": False, "estimated_cost": 1}]),
    custom(candidates=[{"execution_id": 1, "test_case_id": "case", "probability": 0.2, "estimated_cost": 0}]),
    custom(candidates=[custom()["candidates"][0]] * (MAX_CANDIDATES + 1)),
])
def test_validation(app, bad):
    code, _, result = post(app, bad)
    assert code == 422
    assert result["error"]["code"] == "validation_error"


def test_saved_schedule_lifecycle(app, settings):
    result = post(app, custom(save=True))[2]
    saved_id = result["id"]
    reopened = create_app(settings)
    url = f"/schedules/{saved_id}"
    assert get(reopened, url)[2] == result
    assert get(reopened, "/schedules?limit=1")[2]["items"][0]["id"] == saved_id
    assert get(reopened, url + "/export")[2] == result
    assert request(reopened, "/api/v1" + url, "DELETE")[0] == 204
    assert get(reopened, url)[0] == 404


def test_missing_and_changed_artifacts(app, settings):
    assert get(app, "/datasets/missing/models")[0] == 404
    assert get(app, "/datasets/fixture/models")[0] == 200
    assert get(app, "/datasets/fixture/cycles")[0] == 200
    (settings.m2 / "fixture/smoothed/bundle.joblib").write_bytes(b"changed")
    assert get(app, "/datasets/fixture/cycles")[0] == 503
    (settings.m2 / "fixture/holdout_report.json").unlink()
    status, _, response = get(app, "/datasets/fixture/models")
    assert status == 503 and str(settings.m2) not in str(response)
    assert get(app, "/health/ready")[2]["status"] == "degraded"
    assert get(app, "/health/live")[0] == 200


def test_request_guards(app):
    url = "/api/v1/schedules"
    assert request(app, url, "POST", replay(), {"origin": "http://evil.test"})[0] == 403
    assert request(app, url, "POST", replay(), {"host": "evil.test"})[0] == 400
    assert request(app, url, "POST", replay(), {"content-type": "text/plain"})[0] == 415
    assert request(app, url, "POST", headers={"content-length": str(MAX_BODY + 1)}, chunks=[b"{}"])[0] == 413
    assert request(app, url, "POST", chunks=[b"x" * MAX_BODY, b"x"])[0] == 413
    assert request(app, url, "POST", chunks=[b'{broken'])[0] == 422
    for path in ("/datasets/%2e%2e/models", "/datasets/fixture/benchmarks/%2e%2e",
                 "/datasets/fixture/benchmarks/%2e%2e%2f..%2fpyproject.toml", "/schedules/%2e%2e"):
        assert get(app, path)[0] in (404, 422)
    allowed = request(app, url, "POST", custom(), {"origin": "http://127.0.0.1:5173"})
    assert allowed[1][b"access-control-allow-origin"] == b"http://127.0.0.1:5173"


def test_tracking_unavailable_keeps_benchmarks(app):
    status, _, payload = get(app, "/tracking/experiments")
    assert status == 503 and payload["error"]["code"] == "tracking_unavailable"
    assert get(app, "/health/ready")[0] == 200
    assert get(app, "/datasets/fixture/models")[0] == 200


def test_tracking_reads(app, settings):
    store = TrackingStore(settings.tracking_uri)
    client = store.client
    experiment = store.ensure_experiment("fixture")
    run = client.create_run(experiment, run_name="fixture run", tags={"parikshakai.origin": HISTORICAL})
    run_id = run.info.run_id
    client.log_metric(run_id, "holdout.average_precision", 0.6)
    client.log_param(run_id, "source_sha256", "fixture hash")
    name = "parikshakai-fixture"
    client.create_registered_model(name)
    client.create_model_version(name, "file:///private/fixture", run_id=run_id,
                                tags={"parikshakai.bundle_sha256": "fixture bundle"})
    client.set_registered_model_alias(name, "historical-reference", "1")
    experiments = get(app, "/tracking/experiments")[2]
    assert sum(row["historical_runs"] for row in experiments) == 1
    assert get(app, f"/tracking/experiments/{experiment}/runs")[2]["items"][0]["id"] == run_id
    details = get(app, f"/tracking/runs/{run_id}")[2]
    assert details["metrics"] == {"holdout.average_precision": 0.6}
    assert details["parameters"]["source_sha256"] == "fixture hash"
    versions = get(app, "/registry/fixture/versions")[2]
    assert len(versions) == 1 and versions[0]["aliases"] == ["historical-reference"]
    assert get(app, "/registry/fixture/aliases/historical-reference")[2] == versions[0]
    assert "file:///private" not in str(versions)


def test_recorded_lineage(app, settings):
    (settings.pipeline / "dvc.yaml").write_text('stages: {ingest: {outs: [snapshot]}, score: {deps: [snapshot]}}')
    (settings.pipeline / "dvc.lock").write_text('stages: {ingest: {outs: [{path: snapshot, md5: fixture}]}}')
    details = get(app, "/lineage/pipeline")[2]
    assert details["stages"][0]["locked_outputs"][0]["md5"] == "fixture"
    assert details["stages"][1]["requires"] == ["ingest"]
    assert details["stages"][1]["recorded"] is False
    assert details["reproduction"] is None
