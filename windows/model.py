"""Preset and native-renderer adapter, independent of the GUI."""
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_NODES = 64


def find_renderer():
    name = "slave-beast-render" + (".exe" if os.name == "nt" else "")
    for path in (ROOT / name, ROOT / "build" / "Release" / name,
                 ROOT / "build" / name, ROOT / "windows" / name):
        if path.is_file():
            return str(path)
    return shutil.which(name)


def catalog(renderer, *, require_preview=False):
    data = json.loads(subprocess.check_output([renderer, "--list-json"],
                     timeout=10, creationflags=CREATE_FLAGS, encoding="utf-8"))
    if require_preview and not (data.get("preview") and data.get("effectTail") and data.get("sampleEdit") and data.get("expandedDsp") and data.get("granular")):
        raise ValueError("Rebuild slave-beast-render: editor 0.8 requires the granular DSP renderer.")
    return data["rates"], {m["id"]: m for m in data["modules"]}


def bounds(parameter, rate, node=None):
    hi = min(parameter["max"], rate * .49) if parameter["nyquistBound"] else parameter["max"]
    if node and node["type"]=="slice" and parameter["id"]=="index":
        hi = min(hi, node["divisions"])
    return parameter["min"], hi


def parameter_value(parameter, value, low, high):
    value=number(value,low,high,parameter["id"])
    if parameter.get("integer"):
        if value!=int(value):
            raise ValueError(f"{parameter['id']}: expected a whole number")
        return int(value)
    return value


def number(value, low, high, label):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not low <= value <= high or not math.isfinite(value)):
        raise ValueError(f"{label}: expected {low:g}–{high:g}")
    return value


def new_node(kind, modules, rate):
    return {"type": kind, **{p["id"]: min(p["default"], bounds(p, rate)[1])
                            for p in modules[kind]["parameters"]}}


def validate(bank, rates, modules):
    if not isinstance(bank, dict) or bank.get("schemaVersion") != 1:
        raise ValueError("Unsupported preset schema")
    bank = copy.deepcopy(bank)
    buttons = bank.get("buttons")
    if not isinstance(buttons, list) or len(buttons) != 6 or any(
        not isinstance(b, dict) or type(b.get("id")) is not int for b in buttons
    ) or sorted(b["id"] for b in buttons) != list(range(6)):
        raise ValueError("Expected button IDs 0–5, each exactly once")
    bank["buttons"] = sorted(buttons, key=lambda b: b["id"])
    number(bank.get("maxRecordingSeconds", 8), .01, 60, "Input duration")
    number(bank.get("maxOutputSeconds", 16), .01, 60, "Output duration")
    number(bank.get("latencyBudgetMs", 1000), 1, 60000, "Latency budget")
    for button in buttons:
        if not isinstance(button.get("name"), str):
            raise ValueError("Invalid button name")
        rate = button.setdefault("processingSampleRate", 24000)
        if type(rate) is not int or rate not in rates:
            raise ValueError("Unsupported processing sample rate")
        chain = button.get("chain")
        if not isinstance(chain, list) or len(chain) > MAX_NODES:
            raise ValueError("Invalid chain length")
        for node in chain:
            if not isinstance(node, dict) or not isinstance(node.get("type"), str) or node["type"] not in modules:
                raise ValueError("Unknown effect")
            if not isinstance(node.get("bypass", False), bool):
                raise ValueError("Invalid bypass")
            params = modules[node["type"]]["parameters"]
            if set(node) - {"type", "bypass"} - {p["id"] for p in params}:
                raise ValueError(f"Unknown parameter in {node['type']}")
            for p in params:
                key = p["id"]
                lo, hi = bounds(p, rate)
                node[key] = parameter_value(p,node.get(key, min(p["default"], hi)),lo,hi)
            if node["type"] == "crop" and node["start"] >= node["end"]:
                raise ValueError("Crop start must precede end")
            if node["type"]=="slice" and node["index"]>node["divisions"]:
                raise ValueError("Slice index must not exceed divisions")
    return bank


def read_bank(path, rates, modules):
    return validate(json.loads(Path(path).read_text(encoding="utf-8")), rates, modules)


def save_bank(path, bank, rates, modules):
    validated = validate(bank, rates, modules)
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump(validated, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def render_command(renderer, bank, button_id, source, output, metrics, *, trim=True, dry=None):
    button = bank["buttons"][button_id]
    cmd = [renderer, str(source), str(output), "--rate", str(button["processingSampleRate"]),
           "--output-rate", "48000", "--max-input", str(bank.get("maxRecordingSeconds", 8)),
           "--max-output", str(bank.get("maxOutputSeconds", 16)), "--metrics", str(metrics)]
    if dry is not None:
        cmd.extend(["--dry", str(dry)])
    if not trim:
        cmd.append("--no-trim")
    for node in button["chain"]:
        spec = ("!" if node.get("bypass") else "") + node["type"]
        params = [f"{k}={v}" for k, v in node.items() if k not in ("type", "bypass")]
        cmd.extend(["--fx", spec + (":" + ",".join(params) if params else "")])
    return cmd


def slider_position(value, lo, hi, logarithmic=False):
    """Value to normalized slider position; logarithmic on positive ranges."""
    if lo == hi:
        return 0.0
    value = max(lo, min(hi, value))
    if logarithmic and lo > 0:
        return math.log(value / lo) / math.log(hi / lo)
    return (value - lo) / (hi - lo)


def slider_value(position, lo, hi, logarithmic=False):
    position = max(0.0, min(1.0, position))
    if logarithmic and lo > 0:
        return lo * math.exp(position * math.log(hi / lo))
    return lo + position * (hi - lo)


class History:
    """Bounded bank snapshots; slider changes can be grouped by the caller."""
    def __init__(self, maximum=80):
        self.maximum = maximum
        self.past = []
        self.future = []

    def push(self, bank):
        self.past.append(copy.deepcopy(bank))
        self.past = self.past[-self.maximum:]
        self.future.clear()

    def undo(self, bank):
        if not self.past:
            return None
        self.future.append(copy.deepcopy(bank))
        return self.past.pop()

    def redo(self, bank):
        if not self.future:
            return None
        self.past.append(copy.deepcopy(bank))
        return self.future.pop()
