"""Operator configuration for the local API."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

MAX_BODY = 1_048_576
MAX_CANDIDATES = 2_000
MAX_PAGE = 200
COUNT_ORDERS = ("probability", "heap", "random")
COST_ORDERS = ("shortest", "ratio")
COST_SELECTIONS = ("knapsack", "greedy")
ALIASES = ("validation-selected", "historical-reference")


def local_url(value: str) -> str:
    url = urlsplit(value)
    if (url.scheme not in {"http", "https"} or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username or url.password or url.path or url.query or url.fragment):
        raise ValueError("configure a loopback HTTP origin")
    return value


@dataclass(frozen=True)
class Settings:
    config: Path = Path("config/abb.toml")
    m2: Path = Path("data/m2")
    m3: Path = Path("data/m3")
    pipeline: Path = Path(".")
    reproduction: Path = Path("data/m4-verification/comparison.json")
    database: Path = Path("data/app/schedules.db")
    tracking_uri: str | None = None
    demo: Path | None = None
    mlflow_ui: str = "http://127.0.0.1:5000"
    origins: tuple[str, ...] = field(default=("http://127.0.0.1:5173", "http://localhost:5173"))

    def __post_init__(self):
        local_url(self.mlflow_ui)
        for origin in self.origins:
            local_url(origin)

    @classmethod
    def from_env(cls):
        defaults = cls()
        demo_name = os.getenv("PARIKSHAK_DEMO_DIR")
        demo = Path(demo_name).resolve() if demo_name else None
        return cls(
            **{name: Path(os.getenv(f"PARIKSHAK_{name.upper()}", str(getattr(defaults, name))))
               for name in ("config", "m2", "m3", "pipeline", "reproduction")},
            database=Path(os.getenv("PARIKSHAK_DATABASE", str(demo / "schedules.db" if demo else defaults.database))),
            tracking_uri=os.getenv("PARIKSHAK_TRACKING_URI", f"sqlite:///{demo / 'tracking.db'}" if demo else None),
            demo=demo,
            mlflow_ui=os.getenv("PARIKSHAK_MLFLOW_UI", defaults.mlflow_ui),
            origins=tuple(os.getenv("PARIKSHAK_ORIGINS", ",".join(defaults.origins)).split(",")),
        )
