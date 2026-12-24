"""Preset and native-renderer adapter, independent of the GUI."""
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from paths import RESOURCES as ROOT, INSTALL, FROZEN
CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_NODES = 64


def find_renderer():
    name = "slave-beast-render" + (".exe" if os.name == "nt" else "")
    if FROZEN:
        path = INSTALL / name
        return str(path) if path.is_file() else None
    for path in (ROOT / name, ROOT / "build" / "Release" / name,
                 ROOT / "build" / name, ROOT / "windows" / name):
        if path.is_file():
            return str(path)
    return shutil.which(name)


def catalog(renderer, *, require_preview=False):
    data = json.loads(subprocess.check_output([renderer, "--list-json"],
                     timeout=10, creationflags=CREATE_FLAGS, encoding="utf-8"))
    if require_preview and not (data.get("preview") and data.get("effectTail") and data.get("sampleEdit") and data.get("expandedDsp") and data.get("granular") and data.get("automation") and data.get("spectral") and data.get("timePitch") and data.get("eventSlicing")):
        raise ValueError("Rebuild slave-beast-render: editor 0.12 requires the event-slicing DSP renderer.")
    if require_preview and not (data.get("nodeMix") and data.get("rmsTargets")):
        raise ValueError("Rebuild slave-beast-render for node mix and RMS targets.")
    if data.get("nodeMix"):
        for m in data["modules"]:
            # Wrapper parameter, not one of the algorithm's three native slots.
            m["parameters"].append({"id":"wetMix","unit":"%","min":0,"max":100,
                    "default":100,"nyquistBound":False,"integer":True,"modulatable":False})
    return data["rates"], {m["id"]: m for m in data["modules"]}


def fft_window_samples(window_ms, rate):
    """Match native nearest-power-of-two sizing (bounded 256..8192)."""
    want=int(window_ms*rate/1000+.5)
    size=256
    while size<8192 and want>size+size//2:
        size*=2
    return size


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


MOD_SOURCES = ("envelope","sine","triangle","saw","square","randomHold","randomSmooth","follower")
MOD_CURVES = ("linear","smooth","exponential")


def default_modulation(value, lo, hi):
    return {"source":"envelope", "from":value, "to":hi if value < hi else lo,
            "frequencyHz":1.0, "seed":1, "attackMs":10.0, "releaseMs":100.0,
            "sensitivity":1.0, "curve":"linear", "points":[[0,0],[1,1]]}


def validate_modulation(lane, lo, hi):
    if not isinstance(lane, dict) or set(lane)-{"source","from","to","frequencyHz","seed","attackMs","releaseMs","sensitivity","curve","points"}:
        raise ValueError("Invalid modulation fields")
    lane = copy.deepcopy(lane)
    source = lane.get("source","envelope")
    if source not in MOD_SOURCES or lane.get("curve","linear") not in MOD_CURVES:
        raise ValueError("Unknown modulation source or curve")
    lane["source"]=source
    lane["curve"]=lane.get("curve","linear")
    for key,default,minimum,maximum in (
        ("from",lo,lo,hi),("to",hi,lo,hi),("frequencyHz",1,.01,40),
        ("seed",1,1,65535),("attackMs",10,.1,1000),("releaseMs",100,.1,2000),
        ("sensitivity",1,.1,32)):
        lane[key]=number(lane.get(key,default),minimum,maximum,key)
    if lane["seed"]!=int(lane["seed"]):
        raise ValueError("Modulation seed must be an integer")
    lane["seed"]=int(lane["seed"])
    points=lane.get("points",[[0,0],[1,1]] if source=="envelope" else [])
    if not isinstance(points,list):
        raise ValueError("Expected modulation point list")
    if source=="envelope":
        if not 2<=len(points)<=16:
            raise ValueError("Envelope needs 2–16 points")
        previous=-1
        for point in points:
            if not isinstance(point,list) or len(point)!=2:
                raise ValueError("Expected [time, value] point pair")
            t=number(point[0],0,1,"Point time")
            number(point[1],0,1,"Point value")
            if t-previous<1e-5:
                raise ValueError("Envelope times must be strictly increasing")
            previous=t
        if points[0][0]!=0 or points[-1][0]!=1:
            raise ValueError("Envelope must start at 0 and end at 1")
    elif points:
        raise ValueError("Only envelope source accepts points")
    lane["points"]=points
    return lane


def modulation_spec(key,lane):
    pts=";".join(f"{p[0]}={p[1]}" for p in lane["points"])
    return ",".join(map(str,[key,lane["source"],lane["from"],lane["to"],lane["frequencyHz"],
                         lane["seed"],lane["attackMs"],lane["releaseMs"],lane["sensitivity"],lane["curve"],pts]))


def clip_modulation(node,parameter,lo,hi):
    lane=node.get("modulation",{}).get(parameter)
    if lane is None:return 0
    count=0
    for key in ("from","to"):
        old=lane[key];lane[key]=max(lo,min(hi,old));count+=old!=lane[key]
    return count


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
        for key in ("inputRmsDb","outputRmsDb"):
            if button.get(key) is not None:number(button[key],-40,-10,key)
        chain = button.get("chain")
        if not isinstance(chain, list) or len(chain) > MAX_NODES:
            raise ValueError("Invalid chain length")
        for node in chain:
            if not isinstance(node, dict) or not isinstance(node.get("type"), str) or node["type"] not in modules:
                raise ValueError("Unknown effect")
            if not isinstance(node.get("bypass", False), bool):
                raise ValueError("Invalid bypass")
            params = modules[node["type"]]["parameters"]
            if set(node) - {"type", "bypass", "modulation"} - {p["id"] for p in params}:
                raise ValueError(f"Unknown parameter in {node['type']}")
            for p in params:
                key = p["id"]
                lo, hi = bounds(p, rate)
                node[key] = parameter_value(p,node.get(key, min(p["default"], hi)),lo,hi)
            lanes=node.get("modulation",{})
            if not isinstance(lanes,dict):
                raise ValueError("Expected modulation mapping")
            descriptors={p["id"]:p for p in params}
            for key,lane in lanes.items():
                p=descriptors.get(key)
                if not p or not p.get("modulatable"):
                    raise ValueError(f"{node['type']}.{key} does not support modulation")
                lanes[key]=validate_modulation(lane,*bounds(p,rate,node))
            if lanes:node["modulation"]=lanes
            else:node.pop("modulation",None)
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
    for key,flag in (("inputRmsDb","--input-rms-db"),("outputRmsDb","--output-rms-db")):
        if button.get(key) is not None:cmd.extend([flag,str(button[key])])
    if dry is not None:
        cmd.extend(["--dry", str(dry)])
    if not trim:
        cmd.append("--no-trim")
    mod_rows=[]
    for index,node in enumerate(button["chain"]):
        spec = ("!" if node.get("bypass") else "") + node["type"]
        params = [f"{k}={v}" for k, v in node.items() if k not in ("type", "bypass", "modulation") and not (k=="wetMix" and v==100)]
        cmd.extend(["--fx", spec + (":" + ",".join(params) if params else "")])
        for key,lane in node.get("modulation",{}).items():
            spec=modulation_spec(key,lane)
            mod_rows.append(f"{index}|{spec}")
            cmd.extend(["--mod",spec])
    # Windows CreateProcess has a finite command-line budget. The editor's
    # per-render temp directory owns the optional large lane sidecar.
    if len(subprocess.list2cmdline(cmd))>24000 and mod_rows:
        compact=[]
        i=0
        while i<len(cmd):
            if cmd[i]=="--mod":i+=2;continue
            compact.append(cmd[i]);i+=1
        path=Path(str(metrics)+".automation.txt")
        path.write_text("\n".join(mod_rows)+"\n",encoding="ascii")
        compact.extend(["--mod-file",str(path)])
        return compact
    return cmd


def slider_position(value, lo, hi, logarithmic=False):
    """Value to normalized slider position; logarithmic on positive ranges."""
    if lo == hi:
        return 0.0
    value = max(lo, min(hi, value))
    if logarithmic and lo > 0:
        return math.log(value / lo) / math.log(hi / lo)
    if logarithmic and lo == 0:
        return math.log1p(value) / math.log1p(hi)
    return (value - lo) / (hi - lo)


def slider_value(position, lo, hi, logarithmic=False):
    position = max(0.0, min(1.0, position))
    if lo==hi:return lo
    if logarithmic and lo > 0:
        return lo * math.exp(position * math.log(hi / lo))
    if logarithmic and lo == 0:
        return math.expm1(position*math.log1p(hi))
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

