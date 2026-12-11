"""Dataset configuration, immutable source verification, and download."""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO
from urllib.request import urlopen


@dataclass(frozen=True)
class Dataset:
    key: str
    filename: str
    revision: str
    url: str
    size_bytes: int
    sha256: str
    published_records: int

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9_-]+", self.key):
            raise ValueError(f"invalid dataset key: {self.key}")
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.csv", self.filename):
            raise ValueError(f"invalid CSV filename: {self.filename}")
        if not re.fullmatch(r"[0-9a-f]{64}", self.sha256) or self.size_bytes <= 0:
            raise ValueError(f"invalid source integrity metadata for {self.key}")


@dataclass(frozen=True)
class SplitPolicy:
    train_percent: int
    validation_percent: int

    def __post_init__(self) -> None:
        if not (
            type(self.train_percent) is int
            and type(self.validation_percent) is int
            and self.train_percent > 0
            and self.validation_percent > 0
            and self.train_percent + self.validation_percent < 100
        ):
            raise ValueError("split must allocate a positive integer percentage to each partition")

    def assign(self, complete_cycles: list[int]) -> dict[int, str]:
        count = len(complete_cycles)
        if count < 3:
            return {}
        train_end = max(1, min(count - 2, count * self.train_percent // 100))
        validation_end = max(
            train_end + 1,
            min(count - 1, count * (self.train_percent + self.validation_percent) // 100),
        )
        return dict(zip(complete_cycles, (
            ["train"] * train_end
            + ["validation"] * (validation_end - train_end)
            + ["holdout"] * (count - validation_end)
        )))


@dataclass(frozen=True)
class Config:
    raw_dir: Path
    output_dir: Path
    split: SplitPolicy
    datasets: dict[str, Dataset]

    @classmethod
    def read(cls, path: Path) -> "Config":
        with path.open("rb") as stream:
            values = tomllib.load(stream)
        datasets = {key: Dataset(key, **data) for key, data in values["datasets"].items()}
        if not datasets or len({source.filename for source in datasets.values()}) != len(datasets):
            raise ValueError("configure at least one dataset with distinct CSV filenames")
        return cls(
            (path.parent / values["raw_dir"]).resolve(),
            (path.parent / values["output_dir"]).resolve(),
            SplitPolicy(**values["split"]),
            datasets,
        )


def verify(stream: BinaryIO, source: Dataset) -> None:
    size = stream.seek(0, 2)
    stream.seek(0)
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (size, digest) != (source.size_bytes, source.sha256):
        raise ValueError(
            f"{source.key}: source integrity check failed "
            f"(expected {source.size_bytes} bytes and {source.sha256}, got {size} bytes and {digest})"
        )
    stream.seek(0)


def fetch(raw_dir: Path, source: Dataset) -> Path:
    path = raw_dir / source.filename
    raw_dir.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open("rb") as stream:
            verify(stream, source)
        return path

    with NamedTemporaryFile(dir=raw_dir, suffix=".part", delete=False) as staging:
        staged_path = Path(staging.name)
        try:
            with urlopen(source.url, timeout=30) as response:
                while chunk := response.read(128 * 1024):
                    if staging.tell() + len(chunk) > source.size_bytes:
                        raise ValueError(f"{source.key}: download exceeds pinned file size")
                    staging.write(chunk)
            verify(staging, source)
            staging.close()
            staged_path.replace(path)
        finally:
            staged_path.unlink(missing_ok=True)
    return path
