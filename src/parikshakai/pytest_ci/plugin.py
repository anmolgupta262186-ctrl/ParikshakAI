"""pytest hook reporter. Runs inside the target repository's interpreter."""

import json
import os
from pathlib import Path
from time import perf_counter

import pytest


def pytest_configure(config):
    if path := os.environ.get("PARIKSHAK_PYTEST_REQUEST"):
        request = json.loads(Path(path).read_text(encoding="utf-8"))
        config.pluginmanager.register(Reporter(request), "parikshakai-ci-reporter")


class Reporter:
    def __init__(self, request):
        self.request = request
        self.reporting_seconds = 0.0
        self.stream = Path(request["events"]).open("x", encoding="utf-8")

    def emit(self, event, **fields):
        before = perf_counter()
        self.stream.write(json.dumps({"event": event, "at_seconds": before - self.request["clock_origin"], **fields}) + "\n")
        self.stream.flush()
        self.reporting_seconds += perf_counter() - before

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
        items = session.items
        nodes = [item.nodeid for item in items]
        self.emit("collection", node_ids=nodes, errors=session.testsfailed,
                  root_matches=session.config.rootpath.resolve() == Path.cwd().resolve())
        expected = self.request.get("eligible")
        if expected is None or session.testsfailed:
            return
        if (sorted(nodes) != expected or session.config.rootpath.resolve() != Path.cwd().resolve()):
            self.emit("stale")
            pytest.exit("ParikshakAI candidate manifest changed", returncode=6)
        by_id = {item.nodeid: item for item in items}
        wanted = self.request["order"]
        wanted_ids = set(wanted)
        deselected = [item for item in items if item.nodeid not in wanted_ids]
        items[:] = [by_id[node] for node in wanted]
        session.testscollected = len(items)
        if deselected:
            session.config.hook.pytest_deselected(items=deselected)

    def pytest_collectreport(self, report):
        if report.failed:
            self.emit("collection_error", node_id=report.nodeid)

    def pytest_runtest_logstart(self, nodeid):
        self.emit("start", node_id=nodeid)

    def pytest_runtest_logreport(self, report):
        self.emit("report", node_id=report.nodeid, phase=report.when,
                  outcome=report.outcome, xfail=hasattr(report, "wasxfail"), seconds=report.duration)

    def pytest_runtest_logfinish(self, nodeid):
        self.emit("finish", node_id=nodeid)

    def pytest_sessionfinish(self, session, exitstatus):
        self.emit("session_finish", exit_status=int(exitstatus), reporting_seconds=self.reporting_seconds)

    def pytest_unconfigure(self, config):
        self.stream.close()
