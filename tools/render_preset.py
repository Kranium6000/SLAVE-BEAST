#!/usr/bin/env python3
"""Render one button preset using the native shared DSP command-line program."""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", default="slave-beast-render")
    parser.add_argument("--preset", type=Path, required=True)
    parser.add_argument("--button", type=int, required=True, help="numeric preset button ID (zero-based)")
    parser.add_argument("--rate", type=int)
    parser.add_argument("--output-rate", type=int, default=48000)
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--no-trim", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        bank = json.loads(args.preset.read_text(encoding="utf-8"))
        if bank.get("schemaVersion") != 1:
            raise ValueError("Unsupported preset schemaVersion")
        buttons = [b for b in bank["buttons"] if b["id"] == args.button]
        if len(buttons) != 1:
            raise ValueError(f"Expected exactly one button with ID {args.button}")
        button = buttons[0]
        rate = args.rate if args.rate is not None else button.get("processingSampleRate", 24000)
        cmd = [args.renderer, str(args.input), str(args.output), "--rate", str(rate),
               "--output-rate", str(args.output_rate),
               "--max-input", str(bank.get("maxRecordingSeconds", 8)),
               "--max-output", str(bank.get("maxOutputSeconds", 16))]
        for key,flag in (("inputRmsDb","--input-rms-db"),("outputRmsDb","--output-rms-db")):
            value=button.get(key)
            if value is not None:
                if isinstance(value,bool) or not isinstance(value,(int,float)) or not -40<=value<=-10:
                    raise ValueError(f"Invalid {key}")
                cmd.extend([flag,str(value)])
        if args.no_trim:
            cmd.append("--no-trim")
        if args.overwrite:
            cmd.append("--overwrite")
        if args.metrics:
            cmd.extend(["--metrics", str(args.metrics)])
        if len(button["chain"]) > 64:
            raise ValueError("Too many nodes")
        for node in button["chain"]:
            kind = node["type"]
            if not isinstance(kind, str) or not kind.isascii() or not kind.isalnum():
                raise ValueError("Invalid effect type")
            bypass = node.get("bypass", False)
            if not isinstance(bypass, bool):
                raise ValueError("bypass must be boolean")
            values = []
            for key, value in node.items():
                if key in {"type", "bypass"}:
                    continue
                if not key.isascii() or not key.isalnum() or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"Invalid parameter {kind}.{key}")
                values.append(f"{key}={value}")
            spec = ("!" if bypass else "") + kind + (":" + ",".join(values) if values else "")
            cmd.extend(["--fx", spec])
        return subprocess.run(cmd, check=False).returncode
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"SLAVE BEAST preset: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

