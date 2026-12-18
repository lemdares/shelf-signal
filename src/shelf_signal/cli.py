"""Command-line entry point. More subcommands (ingest, ask) are added in later tasks."""

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from shelf_signal import __version__
from shelf_signal import convert as cv
from shelf_signal import download as dl
from shelf_signal import profile as pf


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and return the exit code; the console script passes it to sys.exit."""
    parser = argparse.ArgumentParser(prog="shelf-signal")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command")

    download_parser = subcommands.add_parser(
        "download", help="download the latest Open Library dumps into data/raw/"
    )
    download_parser.add_argument(
        "datasets",
        nargs="*",
        choices=dl.DEFAULT_DATASETS,
        metavar="DATASET",
        help=f"datasets to download (default: {' '.join(dl.DEFAULT_DATASETS)})",
    )
    download_parser.add_argument(
        "--raw-dir",
        type=Path,
        default=Path("data/raw"),
        help="where to save the dumps (default: data/raw, relative to the current directory)",
    )

    profile_parser = subcommands.add_parser(
        "profile", help="profile the downloaded dumps and write docs/profiling/<snapshot>.md"
    )
    profile_parser.add_argument(
        "datasets",
        nargs="*",
        choices=dl.DEFAULT_DATASETS,
        metavar="DATASET",
        help=f"datasets to profile (default: {' '.join(dl.DEFAULT_DATASETS)})",
    )
    profile_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    profile_parser.add_argument("--out-dir", type=Path, default=Path("docs/profiling"))
    profile_parser.add_argument(
        "--snapshot",
        type=dt.date.fromisoformat,
        help="snapshot date YYYY-MM-DD (default: the latest downloaded)",
    )

    convert_parser = subcommands.add_parser(
        "convert", help="convert the downloaded dumps to Parquet in data/parquet/"
    )
    convert_parser.add_argument(
        "datasets",
        nargs="*",
        choices=dl.DEFAULT_DATASETS,
        metavar="DATASET",
        help=f"datasets to convert (default: {' '.join(dl.DEFAULT_DATASETS)})",
    )
    convert_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    convert_parser.add_argument("--out-dir", type=Path, default=Path("data/parquet"))
    convert_parser.add_argument(
        "--snapshot",
        type=dt.date.fromisoformat,
        help="snapshot date YYYY-MM-DD (default: the latest downloaded)",
    )

    args = parser.parse_args(argv)
    if args.command == "download":
        return _download(tuple(args.datasets) or dl.DEFAULT_DATASETS, args.raw_dir)
    if args.command == "profile":
        datasets = tuple(args.datasets) or dl.DEFAULT_DATASETS
        return _profile(datasets, args.raw_dir, args.out_dir, args.snapshot)
    if args.command == "convert":
        datasets = tuple(args.datasets) or dl.DEFAULT_DATASETS
        return _convert(datasets, args.raw_dir, args.out_dir, args.snapshot)
    parser.print_help()
    return 0


def _download(datasets: tuple[str, ...], raw_dir: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # our own log already lists each hop
    try:
        results = dl.download(datasets, raw_dir)
    except dl.DownloadError as exc:
        print(f"download failed: {exc}", file=sys.stderr)
        return 1
    for result in results:
        status = "skipped, already present" if result.skipped else "downloaded"
        print(
            f"{result.dataset}: snapshot {result.snapshot_date}, "
            f"{result.size_bytes} bytes, {status}: {result.path}"
        )
    return 0


def _profile(
    datasets: tuple[str, ...], raw_dir: Path, out_dir: Path, snapshot: dt.date | None
) -> int:
    try:
        report, profiles = pf.profile(datasets, raw_dir, out_dir, snapshot)
    except pf.ProfileError as exc:
        print(f"profile failed: {exc}", file=sys.stderr)
        return 1
    for p in profiles:
        print(
            f"{p.dataset}: {p.rows} rows, {p.rejected_rows} rejected, {p.min_date} to {p.max_date}"
        )
    print(f"report: {report}")
    return 0


def _convert(
    datasets: tuple[str, ...], raw_dir: Path, out_dir: Path, snapshot: dt.date | None
) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        results = cv.convert(datasets, raw_dir, out_dir, snapshot)
    except cv.ConvertError as exc:
        print(f"convert failed: {exc}", file=sys.stderr)
        return 1
    for r in results:
        print(
            f"{r.dataset}: snapshot {r.snapshot}, {r.lines_in} lines in, {r.rows_out} rows out,"
            f" {r.rejected} rejected: {r.path}"
        )
    return 0
