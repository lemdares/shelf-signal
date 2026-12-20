"""The whole ingest in one call: download, convert, load (milestone 1 acceptance)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from shelf_signal import convert as cv
from shelf_signal import download as dl
from shelf_signal import load as ld


class IngestError(Exception):
    """Raised when a step fails; the message names the step."""


@dataclass
class IngestResult:
    downloads: list[dl.DownloadResult]
    conversions: list[cv.ConvertResult]
    loads: list[ld.LoadResult]


def ingest(data_dir: Path = Path("data")) -> IngestResult:
    """Run the three steps in order and stop at the first failure. Safe to re-run."""
    raw_dir, parquet_dir, temp_dir = data_dir / "raw", data_dir / "parquet", data_dir / "tmp"
    try:
        downloads = dl.download(raw_dir=raw_dir)
        # Convert exactly what was published now, not whatever is newest on disk. The
        # files of a new month may appear at different times.
        snapshots = {d.dataset: d.snapshot_date for d in downloads}
        if len(set(snapshots.values())) != 1:
            listed = ", ".join(f"{ds} {date}" for ds, date in snapshots.items())
            raise IngestError(
                f"download: the latest dumps are from different snapshots ({listed});"
                " Open Library may still be publishing, try again later"
            )
        snapshot = downloads[0].snapshot_date
        conversions = cv.convert(
            raw_dir=raw_dir, out_dir=parquet_dir, snapshot=snapshot, temp_dir=temp_dir
        )
        loads = ld.load(
            parquet_dir=parquet_dir, database=data_dir / "shelf_signal.duckdb", temp_dir=temp_dir
        )
    except dl.DownloadError as exc:
        raise IngestError(f"download: {exc}") from exc
    except cv.ConvertError as exc:
        raise IngestError(f"convert: {exc}") from exc
    except ld.LoadError as exc:
        raise IngestError(f"load: {exc}") from exc
    return IngestResult(downloads, conversions, loads)
