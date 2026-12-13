import importlib
import importlib.metadata

import pytest

import shelf_signal


def test_version_falls_back_when_package_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    def not_installed(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", not_installed)
    try:
        importlib.reload(shelf_signal)
        assert shelf_signal.__version__ == "0+unknown"
    finally:
        # Restore the real version so other tests see the installed package.
        monkeypatch.undo()
        importlib.reload(shelf_signal)
    assert shelf_signal.__version__ != "0+unknown"
