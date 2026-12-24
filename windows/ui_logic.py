"""Pure chain-editor interaction and guided range rules."""
from dataclasses import dataclass
import math
import model

CATEGORY_NAMES = {
    "utility": "Utility", "filter": "EQ / Filters", "dynamics": "Dynamics",
    "distortion": "Distortion", "modulation": "Modulation", "delay": "Delay",
    "reverb": "Reverb", "pitch": "Time / Pitch", "granular": "Granular",
    "spectral": "Spectral", "voice": "Voice / Vocoder", "sample": "Sample Editing",
}


def effect_groups(modules, title):
    groups = {}
    for kind, module in modules.items():
        groups.setdefault(module["category"], []).append(kind)
    return [(CATEGORY_NAMES.get(cat, cat.title()), sorted(groups[cat], key=title))
            for cat in (*CATEGORY_NAMES, *sorted(set(groups)-set(CATEGORY_NAMES))) if cat in groups]


def drop_index(source, row, after, count):
    """Insertion boundary in the original list -> destination after removal."""
    if not 0 <= source < count:
        return None
    boundary = count if row is None else row + int(after)
    if not 0 <= boundary <= count:
        return None
    return max(0, min(count-1, boundary - int(source < boundary)))


def play_action(*, has_source, playing, queued, recording, importing):
    if recording or importing or playing or queued:
        return "stop"
    return "play" if has_source else "empty"


# The guide predicts dry lengths only. Echo's optional tail is shortened by
# native preflight, and scratch/runtime limits are independent of dry length.
GROWTH = {
    ("rate", "ratio"): -1,
    ("repeat", "passes"): 1, ("pingPong", "passes"): 1,
    ("eventRepeat", "repeats"): 1,
    ("timeStretch", "ratio"): 1, ("wsola", "ratio"): 1,
    ("paulStretch", "ratio"): 1, ("phaseVocoder", "ratio"): 1,
    ("grainFreeze", "durationSeconds"): 1, ("spectralFreeze", "durationSeconds"): 1,
}
# Practical, reversible defaults for costly extreme ranges. These are editor
# choices, not measured hardware limits. Full range and typing remain available.
PRACTICAL_MAX = {("vocoder", "bands"): 16,("paulStretch", "ratio"): 8, ("spectralFreeze", "durationSeconds"): 4}


def length_after(node, samples, rate):
    if node.get("bypass") or node.get("wetMix",100)==0 or not samples:
        return samples
    wet=_wet_length(node,samples,rate)
    return max(samples,wet) if node.get("wetMix",100)<100 else wet


def _wet_length(node,samples,rate):
    kind = node["type"]
    if kind == "crop":
        return max(0, min(samples, math.ceil(samples*node["end"])) - math.floor(samples*node["start"]))
    if kind == "slice":
        # Native slice boundaries use integer division.
        div, idx = int(node["divisions"]), int(node["index"])
        return samples*idx//div - samples*(idx-1)//div
    if kind in ("repeat", "pingPong", "eventRepeat"):
        return samples*int(node["repeats"] if kind == "eventRepeat" else node["passes"])
    if kind == "rate":
        return math.ceil(samples/node["ratio"])
    if kind in ("timeStretch", "wsola", "paulStretch", "phaseVocoder"):
        return math.ceil(samples*node["ratio"])
    if kind in ("grainFreeze", "spectralFreeze"):
        return max(1, math.floor(node["durationSeconds"]*rate+.5))
    return samples


def peak_length(chain, samples, rate, change=None):
    peak = samples
    for i, original in enumerate(chain):
        node = original
        if change and i == change[0]:
            node = {**original, change[1]: change[2], "bypass": False}
        samples = length_after(node, samples, rate)
        peak = max(peak, samples)
    return peak


@dataclass(frozen=True)
class Range:
    low: float
    high: float
    hard_low: float
    hard_high: float
    reason: str = ""

    @property
    def restricted(self):
        return self.low != self.hard_low or self.high != self.hard_high


def guided_range(parameter, bank, button_id, node_id, input_seconds, *, full=False):
    button = bank["buttons"][button_id]
    chain, rate = button["chain"], button["processingSampleRate"]
    node = chain[node_id]
    lo, hi = model.bounds(parameter, rate, node)
    key = (node["type"], parameter["id"])
    direction = GROWTH.get(key)
    if full:
        return Range(lo,hi,lo,hi)
    # Above processing rate, rate reduction is a no-op. FFT windows above
    # the maximum supported size add no new resolution.
    if key==("rateReduce","targetHz"):
        return Range(lo,min(hi,rate),lo,hi,"Useful range")
    if parameter["id"]=="windowMs":
        return Range(lo,max(lo,min(hi,8192*1000/rate)),lo,hi,"Useful FFT range")
    if direction is None:
        return Range(lo,hi,lo,hi)
    # Use a conservative ceil for the input length.
    n = math.ceil(max(0, input_seconds)*rate)
    cap = max(0, math.floor(bank.get("maxOutputSeconds",16)*rate))
    g_lo, g_hi = lo, min(hi, PRACTICAL_MAX.get(key, hi))
    reason = "Guided range"
    def fits(value):
        return peak_length(chain,n,rate,(node_id,parameter["id"],value)) <= cap
    best = g_lo if direction > 0 else g_hi
    worst = g_hi if direction > 0 else g_lo
    if not fits(best):
        # Even the cheapest value cannot repair some other stage. Do not
        # misrepresent it as feasible; offer full precision and a warning.
        return Range(lo,hi,lo,hi,"Chain exceeds output capacity")
    if not fits(worst):
        if parameter.get("integer"):
            values = [x for x in range(math.ceil(g_lo),math.floor(g_hi)+1) if fits(x)]
            g_lo,g_hi = min(values),max(values)
        else:
            good,bad=best,worst
            for _ in range(24):
                mid=(good+bad)/2
                if fits(mid):
                    good=mid
                else:
                    bad=mid
            nearest=max(g_lo,min(g_hi,round(good,3)))
            if direction>0:
                g_hi=nearest if fits(nearest) else max(g_lo,math.floor(good*1000)/1000)
            else:
                g_lo=nearest if fits(nearest) else min(g_hi,math.ceil(good*1000)/1000)
        reason = "Output-capacity guide"
    return Range(g_lo,g_hi,lo,hi,reason if (g_lo,g_hi)!=(lo,hi) else "")

