"""Command-line entry point. More subcommands (ingest, ask) are added in later tasks."""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from shelf_signal import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and return the exit code; the console script passes it to sys.exit."""
    from shelf_signal.download import DEFAULT_DATASETS

    parser = argparse.ArgumentParser(prog="shelf-signal")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command")

    download_parser = subcommands.add_parser(
        "download", help="download the latest Open Library dumps into data/raw/"
    )
    download_parser.add_argument(
        "datasets",
        nargs="*",
        choices=DEFAULT_DATASETS,
        metavar="DATASET",
        help=f"datasets to download (default: {' '.join(DEFAULT_DATASETS)})",
    )
    download_parser.add_argument(
        "--raw-dir",
        type=Path,
        default=Path("data/raw"),
        help="where to save the dumps (default: data/raw, relative to the repo root)",
    )

    args = parser.parse_args(argv)
    if args.command == "download":
        return _download(tuple(args.datasets) or DEFAULT_DATASETS, args.raw_dir)
    parser.print_help()
    return 0


def _download(datasets: tuple[str, ...], raw_dir: Path) -> int:
    from shelf_signal.download import DownloadError, download

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # our own log already lists each hop
    try:
        results = download(datasets, raw_dir)
    except DownloadError as exc:
        print(f"download failed: {exc}", file=sys.stderr)
        return 1
    for result in results:
        status = "skipped, already present" if result.skipped else "downloaded"
        print(
            f"{result.dataset}: snapshot {result.snapshot_date}, "
            f"{result.size_bytes} bytes, {status}: {result.path}"
        )
    return 0
