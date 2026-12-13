"""Command-line entry point. Subcommands (ingest, ask) are added in later tasks."""

import argparse
from collections.abc import Sequence

from shelf_signal import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and return the exit code; the console script passes it to sys.exit."""
    parser = argparse.ArgumentParser(prog="shelf-signal")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0
