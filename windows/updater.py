"""Public GitHub release checks and bounded, verified installer downloads."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from version import APP_VERSION

REPO = "Kranium6000/SLAVE-BEAST"
RELEASES_URL = f"https://github.com/{REPO}/releases"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
MAX_INSTALLER = 250 * 1024 * 1024
MAX_METADATA = 1024 * 1024


def version_tuple(text):
    if not isinstance(text, str) or not re.fullmatch(r"v?\d{1,5}\.\d{1,5}\.\d{1,5}", text):
        raise ValueError("Invalid stable version")
    return tuple(map(int, text.lstrip("v").split(".")))


def installer_name(version):
    return f"SLAVE-BEAST-{version}-Setup-x64.exe"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str


def parse_release(data, installed=APP_VERSION):
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name", "")
    if version_tuple(tag) <= version_tuple(installed):
        return None
    ver = tag.removeprefix("v")
    name = installer_name(ver)
    expected = f"{RELEASES_URL}/download/v{ver}/{name}"
    for asset in data.get("assets", []):
        if asset.get("name") != name:
            continue
        size, digest = asset.get("size"), asset.get("digest")
        if (asset.get("browser_download_url") != expected
                or type(size) is not int or not 0 < size <= MAX_INSTALLER
                or not isinstance(digest, str)
                or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest)):
            raise ValueError("Release installer metadata is invalid or missing its SHA-256 digest")
        return Release(ver, expected, size, digest[7:].lower())
    raise ValueError("New release does not contain a Windows installer")


def request(url, accept):
    return Request(url, headers={"User-Agent": f"Slave-Beast/{APP_VERSION}",
                                 "Accept": accept})


def check():
    with urlopen(request(API, "application/vnd.github+json"), timeout=12) as res:
        data = res.read(MAX_METADATA + 1)
    if len(data) > MAX_METADATA:
        raise ValueError("Release metadata too large")
    return parse_release(json.loads(data))


def download(release, directory, *, opener=urlopen):
    # A private per-download directory avoids collisions and overwriting a file.
    folder = Path(tempfile.mkdtemp(prefix="update-", dir=directory))
    target = folder / installer_name(release.version)
    try:
        # Validate even when called outside of parse_release.
        version_tuple(release.version)
        if (release.url != f"{RELEASES_URL}/download/v{release.version}/{target.name}"
                or not 0 < release.size <= MAX_INSTALLER
                or not re.fullmatch(r"[a-f0-9]{64}", release.sha256)):
            raise ValueError("Invalid installer metadata")
        hasher = hashlib.sha256()
        total = 0
        with opener(request(release.url, "application/octet-stream"), timeout=30) as res:
            url = urlsplit(res.geturl())
            if url.scheme != "https" or url.hostname not in (
                    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
                raise ValueError("Unexpected installer download host")
            with target.open("xb") as out:
                while True:
                    chunk = res.read(128 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > release.size:
                        raise ValueError("Installer exceeded expected size")
                    hasher.update(chunk)
                    out.write(chunk)
        if total != release.size or hasher.hexdigest() != release.sha256:
            raise ValueError("Installer size or SHA-256 does not match the release")
        return target
    except BaseException:
        target.unlink(missing_ok=True)
        folder.rmdir()
        raise
