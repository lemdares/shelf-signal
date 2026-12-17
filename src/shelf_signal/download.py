"""Download Open Library monthly dumps safely (spec section 4, ADR 0009).

Each `_latest` URL redirects to a dated file on archive.org. We follow the
redirects one hop at a time, check every hop, take the snapshot date from the
dated filename, and stream the file to a temporary name in `data/raw/` before
renaming it. If the dated file already exists, the download is skipped, so
re-running within a month does nothing.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from shelf_signal import __version__

log = logging.getLogger(__name__)

LATEST_URL = "https://openlibrary.org/data/ol_dump_{dataset}_latest.txt.gz"

# Datasets this command accepts, with a maximum size of about 10x the size seen
# on 2026-12-13 (ratings 9.5 MB, reading log 128 MB). Works and authors come in M2.
MB = 10**6
MAX_BYTES = {
    "ratings": 100 * MB,
    "reading-log": 1500 * MB,
}
DEFAULT_DATASETS = tuple(MAX_BYTES)

MAX_HOPS = 5
# openlibrary.org only exactly; archive.org also with subdomains (its mirrors, e.g. ia800603).
EXACT_HOSTS = ("openlibrary.org",)
SUBDOMAIN_HOSTS = ("archive.org",)
FILENAME_RE = re.compile(
    r"^ol_dump_(ratings|reading-log|works|authors)_(\d{4}-\d{2}-\d{2})\.txt\.gz$"
)
USER_AGENT = f"shelf-signal/{__version__} (+https://github.com/lemdares/shelf-signal)"
# The httpx timeout applies per read, so a server sending a trickle of bytes could
# keep a download alive for hours. This caps the whole file. 2026-12-16: 128 MB took ~4 min.
MAX_SECONDS_PER_FILE = 60 * 60
_clock = time.monotonic  # replaced in tests


class DownloadError(Exception):
    """Raised when a download breaks one of the safety rules or fails."""


@dataclass(frozen=True)
class DownloadResult:
    """Outcome for one dataset. When skipped, size_bytes is the size of the existing file."""

    dataset: str
    snapshot_date: dt.date
    path: Path
    size_bytes: int
    skipped: bool


def check_url(url: httpx.URL) -> None:
    """Fail unless the URL is HTTPS to an allowed host, with no userinfo or explicit port."""
    if url.scheme != "https":
        raise DownloadError(f"not HTTPS: {url}")
    if url.userinfo:
        raise DownloadError(f"URL contains user info: {url.host}")
    # httpx normalises the default port (443) to None, so any port left is non-default.
    if url.port is not None:
        raise DownloadError(f"non-default port {url.port}: {url.host}")
    host = url.host.lower()
    allowed = host in EXACT_HOSTS or any(
        host == domain or host.endswith("." + domain) for domain in SUBDOMAIN_HOSTS
    )
    if not allowed:
        raise DownloadError(f"host not allowed: {host}")


def parse_filename(url: httpx.URL, dataset: str) -> tuple[str, dt.date]:
    """Return the dated filename and snapshot date taken from the final URL."""
    # Use the path as sent (still percent-encoded): url.path decodes %2F into "/",
    # which would hide an encoded slash inside the last segment.
    raw_path = url.raw_path.split(b"?", 1)[0].decode("ascii", errors="replace")
    filename = raw_path.rsplit("/", 1)[-1]
    match = FILENAME_RE.fullmatch(filename)
    if not match:
        raise DownloadError(f"unexpected filename: {filename!r}")
    if match.group(1) != dataset:
        raise DownloadError(f"filename {filename!r} is not for dataset {dataset!r}")
    try:
        snapshot_date = dt.date.fromisoformat(match.group(2))
    except ValueError as exc:
        raise DownloadError(f"invalid date in filename {filename!r}") from exc
    return filename, snapshot_date


def safe_target(raw_dir: Path, filename: str) -> Path:
    """Return raw_dir/filename, failing if it would resolve outside raw_dir."""
    root = raw_dir.resolve()
    target = (root / filename).resolve()
    if target.parent != root:
        raise DownloadError(f"path escapes {raw_dir}: {filename!r}")
    return target


def remove_stale_parts(raw_dir: Path, dataset: str) -> None:
    """Delete temp files a hard-killed earlier run left behind (Ctrl+C is cleaned up already)."""
    for stale in raw_dir.glob(f".ol_dump_{dataset}_*.part"):
        log.warning("%s: removing leftover temp file %s", dataset, stale.name)
        stale.unlink(missing_ok=True)


def download_dataset(client: httpx.Client, dataset: str, raw_dir: Path) -> DownloadResult:
    """Download one dataset's latest dump into raw_dir, or skip it if already there."""
    if dataset not in MAX_BYTES:
        raise DownloadError(f"unknown dataset {dataset!r}; expected one of {DEFAULT_DATASETS}")
    raw_dir.mkdir(parents=True, exist_ok=True)
    remove_stale_parts(raw_dir, dataset)

    url = httpx.URL(LATEST_URL.format(dataset=dataset))
    for _hop in range(MAX_HOPS + 1):
        check_url(url)
        log.info("%s: GET %s", dataset, url)
        with client.stream("GET", url) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise DownloadError(f"redirect without Location from {url}")
                try:
                    url = url.join(location)
                except httpx.InvalidURL as exc:
                    raise DownloadError(f"malformed redirect Location from {url}") from exc
                continue
            if response.status_code != 200:
                raise DownloadError(f"HTTP {response.status_code} from {url}")
            return _save(response, url, dataset, raw_dir)
    raise DownloadError(f"more than {MAX_HOPS} redirects for {dataset}")


def _save(response: httpx.Response, url: httpx.URL, dataset: str, raw_dir: Path) -> DownloadResult:
    filename, snapshot_date = parse_filename(url, dataset)
    target = safe_target(raw_dir, filename)
    log.info("%s: snapshot %s", dataset, snapshot_date.isoformat())

    if target.exists():
        size = target.stat().st_size
        log.info("%s: %s already exists (%d bytes), skipping", dataset, target.name, size)
        return DownloadResult(dataset, snapshot_date, target, size, skipped=True)

    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding != "identity":
        # We ask for identity; an encoded reply would save a re-compressed file.
        raise DownloadError(f"{filename}: unexpected Content-Encoding {encoding!r}")

    length_header = response.headers.get("content-length")
    # isascii(): str.isdigit() alone also accepts digits like "²", which int() rejects.
    if length_header is None or not (length_header.isascii() and length_header.isdigit()):
        raise DownloadError(f"missing or invalid Content-Length for {filename}")
    expected = int(length_header)
    if expected == 0:
        raise DownloadError(f"{filename}: server reports an empty file")
    if expected > MAX_BYTES[dataset]:
        raise DownloadError(
            f"{filename} is {expected} bytes, above the {MAX_BYTES[dataset]} byte limit"
        )

    # Temporary file in the same directory, so the final rename is atomic.
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{filename}.", suffix=".part")
    tmp_path = Path(tmp_name)
    try:
        received = 0
        started = _clock()
        with os.fdopen(fd, "wb") as out:
            # iter_raw: bytes as sent, not decoded, so they match Content-Length.
            # No chunk size: httpx would otherwise hold bytes back until a full chunk
            # arrived, and a trickling server would never reach the checks below.
            for chunk in response.iter_raw():
                received += len(chunk)
                if received > expected:
                    raise DownloadError(f"{filename}: received more than {expected} bytes")
                if _clock() - started > MAX_SECONDS_PER_FILE:
                    raise DownloadError(
                        f"{filename}: took longer than {MAX_SECONDS_PER_FILE // 60} minutes"
                    )
                out.write(chunk)
        if received != expected:
            raise DownloadError(f"{filename}: received {received} of {expected} bytes")
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    log.info("%s: saved %s (%d bytes)", dataset, target.name, received)
    return DownloadResult(dataset, snapshot_date, target, received, skipped=False)


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """HTTP client that never follows redirects itself; download_dataset checks each hop."""
    return httpx.Client(
        follow_redirects=False,
        # identity: the dumps are already gzip files, so ask for them unchanged.
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        timeout=httpx.Timeout(30.0),
        transport=transport,
    )


def download(
    datasets: tuple[str, ...] = DEFAULT_DATASETS,
    raw_dir: Path = Path("data/raw"),
    transport: httpx.BaseTransport | None = None,
) -> list[DownloadResult]:
    """Download each dataset; stops at the first failure."""
    with make_client(transport) as client:
        try:
            return [download_dataset(client, dataset, raw_dir) for dataset in datasets]
        except httpx.HTTPError as exc:  # timeouts, connection errors, broken streams
            raise DownloadError(f"network error: {exc}") from exc
        except OSError as exc:  # disk full, no permission, --raw-dir is a file
            raise DownloadError(f"file error: {exc}") from exc
