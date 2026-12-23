"""User files live outside the replaceable distribution directory."""
import os
from pathlib import Path
import sys
import json
import tempfile

DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SLAVE BEAST"
BANKS = DATA / "Banks"
SETTINGS = DATA / "settings.json"
UPDATES = DATA / "Updates"
FROZEN = bool(getattr(sys, "frozen", False))
RESOURCES = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[1]
INSTALL = Path(sys.executable).resolve().parent if FROZEN else RESOURCES


def read_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_settings(data):
    DATA.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=DATA, prefix="settings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out)
        os.replace(filename, SETTINGS)
    finally:
        Path(filename).unlink(missing_ok=True)
