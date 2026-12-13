"""Shelf Signal: book and reading-habit data platform."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("shelf-signal")
except PackageNotFoundError:  # imported from source without `uv sync`
    __version__ = "0+unknown"
