"""Tests for the dump downloader. A fake transport stands in for the network."""

import datetime as dt
import gzip
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import httpx
import pytest

from shelf_signal import download as dl
from shelf_signal.cli import main

LATEST = "https://openlibrary.org/data/ol_dump_ratings_latest.txt.gz"
ITEM = "https://archive.org/download/ol_dump_2026-11-30/ol_dump_ratings_2026-11-30.txt.gz"
MIRROR = (
    "https://ia800603.us.archive.org/1/items/ol_dump_2026-11-30/ol_dump_ratings_2026-11-30.txt.gz"
)
BODY = gzip.compress(b"made-up test bytes, not real data\n" * 10)


def redirect(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


def file_response(body: bytes = BODY, length: str | None = None, **headers: str) -> httpx.Response:
    hdrs = {"content-length": str(len(body)) if length is None else length, **headers}
    if length == "omit":
        del hdrs["content-length"]
    return httpx.Response(200, headers=hdrs, stream=httpx.ByteStream(body))


def routes(table: dict[str, Callable[[], httpx.Response]], seen: list[str] | None = None):
    """Fake transport answering from a URL -> response table; unknown URLs fail the test."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if seen is not None:
            seen.append(url)
        assert url in table, f"unexpected request to {url}"
        return table[url]()

    return httpx.MockTransport(handler)


def chain(final: Callable[[], httpx.Response], last_url: str = MIRROR) -> dict:
    """The real chain seen on 2026-12-13: openlibrary.org -> archive.org -> mirror host."""
    return {LATEST: lambda: redirect(ITEM), ITEM: lambda: redirect(last_url), last_url: final}


def leftovers(raw_dir: Path) -> list[str]:
    return sorted(p.name for p in raw_dir.iterdir()) if raw_dir.exists() else []


# --- happy path and idempotency ---------------------------------------------------------


def test_downloads_through_redirect_chain(tmp_path: Path) -> None:
    [result] = dl.download(("ratings",), tmp_path, routes(chain(file_response)))

    assert result.snapshot_date == dt.date(2026, 11, 30)
    assert result.path == tmp_path / "ol_dump_ratings_2026-11-30.txt.gz"
    assert result.path.read_bytes() == BODY
    assert result.size_bytes == len(BODY)
    assert not result.skipped
    assert leftovers(tmp_path) == ["ol_dump_ratings_2026-11-30.txt.gz"]


def test_second_run_skips_existing_file(tmp_path: Path) -> None:
    dl.download(("ratings",), tmp_path, routes(chain(file_response)))

    def must_not_read() -> httpx.Response:
        # A stream that fails if anyone reads it proves the body was not downloaded.
        class Explodes(httpx.SyncByteStream):
            def __iter__(self):
                raise AssertionError("body was read on a skipped download")

        return httpx.Response(200, headers={"content-length": "999"}, stream=Explodes())

    [result] = dl.download(("ratings",), tmp_path, routes(chain(must_not_read)))
    assert result.skipped
    assert result.path.read_bytes() == BODY


def test_asks_for_unencoded_files(tmp_path: Path) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["accept-encoding"])
        return chain(file_response)[str(request.url)]()

    dl.download(("ratings",), tmp_path, httpx.MockTransport(handler))
    assert set(sent) == {"identity"}


def test_rejects_encoded_response(tmp_path: Path) -> None:
    # A mirror gzipping the already-gzipped dump would save a double-compressed file.
    final = lambda: file_response(**{"content-encoding": "gzip"})  # noqa: E731
    with pytest.raises(dl.DownloadError, match="Content-Encoding"):
        dl.download(("ratings",), tmp_path, routes(chain(final)))
    assert leftovers(tmp_path) == []


def test_sends_user_agent_without_personal_details(tmp_path: Path) -> None:
    agents: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        agents.append(request.headers["user-agent"])
        return chain(file_response)[str(request.url)]()

    dl.download(("ratings",), tmp_path, httpx.MockTransport(handler))
    assert set(agents) == {dl.USER_AGENT}
    assert "@" not in dl.USER_AGENT


# --- redirect hop rules -----------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://archive.org/download/x/ol_dump_ratings_2026-11-30.txt.gz",
        "https://example.com/ol_dump_ratings_2026-11-30.txt.gz",
        "https://evilarchive.org/ol_dump_ratings_2026-11-30.txt.gz",
        "https://archive.org.evil.com/ol_dump_ratings_2026-11-30.txt.gz",
        "https://x.openlibrary.org/ol_dump_ratings_2026-11-30.txt.gz",  # only exact openlibrary.org
        "https://user:pw@archive.org/ol_dump_ratings_2026-11-30.txt.gz",
        "https://archive.org:8443/ol_dump_ratings_2026-11-30.txt.gz",
    ],
)
def test_rejects_bad_redirect_hop(tmp_path: Path, bad_url: str) -> None:
    seen: list[str] = []
    transport = routes({LATEST: lambda: redirect(bad_url)}, seen)
    with pytest.raises(dl.DownloadError):
        dl.download(("ratings",), tmp_path, transport)
    assert seen == [LATEST]  # the bad hop was never requested
    assert leftovers(tmp_path) == []


def test_accepts_explicit_default_port(tmp_path: Path) -> None:
    final_url = "https://archive.org:443/download/x/ol_dump_ratings_2026-11-30.txt.gz"
    # httpx drops the default port, so the request arrives without ":443".
    requested = str(httpx.URL(final_url))
    assert ":443" not in requested
    transport = routes({LATEST: lambda: redirect(final_url), requested: file_response})
    [result] = dl.download(("ratings",), tmp_path, transport)
    assert result.path.exists()


def redirect_chain(n: int) -> dict:
    """LATEST plus n redirects in total, the last one landing on the dated file."""
    urls = [LATEST] + [f"https://archive.org/hop{i}" for i in range(1, n)] + [ITEM]
    table = {here: (lambda there=there: redirect(there)) for here, there in pairwise(urls)}
    table[ITEM] = file_response
    return table


def test_allows_exactly_max_redirects(tmp_path: Path) -> None:
    [result] = dl.download(("ratings",), tmp_path, routes(redirect_chain(dl.MAX_HOPS)))
    assert result.path.exists()


def test_rejects_one_redirect_too_many(tmp_path: Path) -> None:
    with pytest.raises(dl.DownloadError, match="redirects"):
        dl.download(("ratings",), tmp_path, routes(redirect_chain(dl.MAX_HOPS + 1)))


def test_follows_relative_redirect(tmp_path: Path) -> None:
    final_url = "https://openlibrary.org/data/ol_dump_ratings_2026-11-30.txt.gz"
    transport = routes(
        {LATEST: lambda: redirect("ol_dump_ratings_2026-11-30.txt.gz"), final_url: file_response}
    )
    [result] = dl.download(("ratings",), tmp_path, transport)
    assert result.path.exists()


def test_rejects_malformed_redirect(tmp_path: Path) -> None:
    # httpx itself may reject the Location first; either way it must be a DownloadError.
    with pytest.raises(dl.DownloadError, match="(?i)location"):
        dl.download(("ratings",), tmp_path, routes({LATEST: lambda: redirect("https://[::1/x")}))


def test_rejects_redirect_without_location(tmp_path: Path) -> None:
    with pytest.raises(dl.DownloadError, match="Location"):
        dl.download(("ratings",), tmp_path, routes({LATEST: lambda: httpx.Response(302)}))


def test_rejects_http_error_status(tmp_path: Path) -> None:
    transport = routes(chain(lambda: httpx.Response(404)))
    with pytest.raises(dl.DownloadError, match="404"):
        dl.download(("ratings",), tmp_path, transport)


# --- filename rules ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "final_url",
    [
        "https://archive.org/download/x/ol_dump_reading-log_2026-11-30.txt.gz",  # other dataset
        "https://archive.org/download/x/ol_dump_ratings_2026-02-30.txt.gz",  # impossible date
        "https://archive.org/download/x/ol_dump_ratings_latest.txt.gz",  # no date
        "https://archive.org/download/x/ol_dump_ratings_2026-11-30.txt.gz.exe",
        "https://archive.org/download/x/..%2Fol_dump_ratings_2026-11-30.txt.gz",
        "https://archive.org/download/x/",
    ],
)
def test_rejects_bad_filename(tmp_path: Path, final_url: str) -> None:
    transport = routes({LATEST: lambda: redirect(final_url), final_url: file_response})
    with pytest.raises(dl.DownloadError):
        dl.download(("ratings",), tmp_path, transport)
    assert leftovers(tmp_path) == []


def test_safe_target_rejects_escape(tmp_path: Path) -> None:
    with pytest.raises(dl.DownloadError):
        dl.safe_target(tmp_path, "../outside.txt.gz")


def test_removes_leftover_temp_files_before_downloading(tmp_path: Path) -> None:
    stale = tmp_path / ".ol_dump_ratings_2026-11-30.txt.gz.abc123.part"
    other = tmp_path / ".ol_dump_reading-log_2026-11-30.txt.gz.def456.part"
    stale.write_bytes(b"left by a killed run")
    other.write_bytes(b"belongs to another dataset")
    dl.download(("ratings",), tmp_path, routes(chain(file_response)))
    assert not stale.exists()
    assert other.exists()


def test_raw_dir_that_is_a_file_gives_download_error(tmp_path: Path) -> None:
    not_a_dir = tmp_path / "raw"
    not_a_dir.write_text("oops")
    with pytest.raises(dl.DownloadError, match="file error"):
        dl.download(("ratings",), not_a_dir, routes({}))


def test_rejects_unknown_dataset(tmp_path: Path) -> None:
    with pytest.raises(dl.DownloadError, match="unknown dataset"):
        dl.download(("works",), tmp_path, routes({}))


# --- size rules and cleanup -------------------------------------------------------------


@pytest.mark.parametrize(
    ("final", "message"),
    [
        (lambda: file_response(length="omit"), "Content-Length"),
        (lambda: file_response(length="abc"), "Content-Length"),
        (  # superscript two: str.isdigit() accepts it, int() does not
            lambda: httpx.Response(
                200,
                headers=[(b"content-length", "\u00b2".encode())],
                stream=httpx.ByteStream(BODY),
            ),
            "Content-Length",
        ),
        (lambda: file_response(body=b"", length="0"), "empty"),
        (lambda: file_response(length=str(len(BODY) + 10)), "received"),  # cut short
        (lambda: file_response(length=str(len(BODY) - 10)), "more than"),  # too long
        (lambda: file_response(length=str(dl.MAX_BYTES["ratings"] + 1)), "limit"),
    ],
)
def test_size_problems_fail_and_leave_no_files(
    tmp_path: Path, final: Callable[[], httpx.Response], message: str
) -> None:
    with pytest.raises(dl.DownloadError, match=message):
        dl.download(("ratings",), tmp_path, routes(chain(final)))
    assert leftovers(tmp_path) == []


def test_slow_download_fails_after_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticks = iter([0, dl.MAX_SECONDS_PER_FILE + 1])  # start, then first chunk "an hour later"
    monkeypatch.setattr(dl, "_clock", lambda: next(ticks))
    with pytest.raises(dl.DownloadError, match="minutes"):
        dl.download(("ratings",), tmp_path, routes(chain(file_response)))
    assert leftovers(tmp_path) == []


def test_trickling_server_hits_time_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A server sending a few bytes at a time never fills a large chunk; the time
    # limit must still be checked on every read, not only on full chunks.
    pieces = [BODY[i : i + 5] for i in range(0, len(BODY), 5)]
    reads = 0

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal reads
            for piece in pieces:
                reads += 1
                yield piece

    clock = iter(range(0, 10**6, 1000))  # each clock reading is 1000 s later
    monkeypatch.setattr(dl, "_clock", lambda: next(clock))
    final = lambda: httpx.Response(  # noqa: E731
        200, headers={"content-length": str(len(BODY))}, stream=Trickle()
    )
    with pytest.raises(dl.DownloadError, match="minutes"):
        dl.download(("ratings",), tmp_path, routes(chain(final)))
    assert reads < len(pieces)  # stopped before the body was finished
    assert leftovers(tmp_path) == []


def test_network_error_during_body_leaves_no_files(tmp_path: Path) -> None:
    class Breaks(httpx.SyncByteStream):
        def __iter__(self):
            yield BODY[:10]
            raise httpx.ReadError("connection dropped")

    final = lambda: httpx.Response(  # noqa: E731
        200, headers={"content-length": str(len(BODY))}, stream=Breaks()
    )
    with pytest.raises(dl.DownloadError, match="network error"):
        dl.download(("ratings",), tmp_path, routes(chain(final)))
    assert leftovers(tmp_path) == []


# --- command line -----------------------------------------------------------------------


def test_cli_rejects_unknown_dataset(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["download", "works"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_cli_reports_failure_with_exit_code_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def fail(*_args, **_kwargs):
        raise dl.DownloadError("host not allowed: example.com")

    monkeypatch.setattr(dl, "download", fail)
    assert main(["download", "--raw-dir", str(tmp_path)]) == 1
    assert "download failed: host not allowed" in capsys.readouterr().err


def test_cli_defaults_to_both_datasets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[tuple[str, ...], Path]] = []
    monkeypatch.setattr(
        dl, "download", lambda datasets, raw_dir: calls.append((datasets, raw_dir)) or []
    )
    assert main(["download", "--raw-dir", str(tmp_path)]) == 0
    assert calls == [(("ratings", "reading-log"), tmp_path)]
