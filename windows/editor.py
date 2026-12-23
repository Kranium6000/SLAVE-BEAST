"""SLAVE BEAST desktop chain editor; Python 3.10+ and native renderer."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import model

BG = "#17191d"
PANEL = "#22252a"
FG = "#e3e3df"
DIM = "#a9adb5"
ACCENT = "#b33d48"
NAMES = {"gain":"Gain", "reverse":"Reverse", "ring":"Ring Mod", "echo":"Echo",
         "rate":"Varispeed", "crop":"Crop", "lowpass":"Low-pass", "highpass":"High-pass",
         "allpass":"All-pass", "peakEq":"Peak EQ", "waveshape":"Waveshaper", "normalize":"Normalize"}


def title(kind):
    return NAMES.get(kind, kind)


class Editor:
    def __init__(self, root, renderer, rates, modules):
        self.root, self.renderer, self.rates, self.modules = root, renderer, rates, modules
        self.bank = model.read_bank(model.ROOT / "docs" / "PRESET_EXAMPLE.json", rates, modules)
        self.bank_path = None
        self.dirty = False
        self.button_id, self.node_id = 0, None
        self.source = None
        self.result = None
        self.job = None
        self.work = tempfile.TemporaryDirectory(prefix="slave-beast-")
        self.sequence = 0
        self.build()
        self.refresh()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    @property
    def button(self):
        return self.bank["buttons"][self.button_id]

    @property
    def chain(self):
        return self.button["chain"]

    def build(self):
        r = self.root
        r.title("SLAVE BEAST — Chain Editor")
        r.geometry("1100x680")
        r.minsize(890, 550)
        r.configure(bg=BG)
        style = ttk.Style(r)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=PANEL,
                        bordercolor=PANEL, troughcolor=PANEL, font=("Segoe UI", 10))
        style.configure("TButton", background=PANEL, padding=(10, 7))
        style.map("TButton", background=[("active", "#373b42"), ("disabled", BG)],
                  foreground=[("disabled", "#777a80")])
        style.configure("Accent.TButton", background=ACCENT, foreground="white")
        style.configure("TCombobox", selectbackground=PANEL, selectforeground=FG)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, rowheight=36)
        style.map("Treeview", background=[("selected", ACCENT)])
        style.configure("Treeview.Heading", background=BG, foreground=DIM)
        r.option_add("*TCombobox*Listbox.background", PANEL)
        r.option_add("*TCombobox*Listbox.foreground", FG)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

        top = ttk.Frame(r, padding=14)
        top.pack(fill="x")
        ttk.Label(top, text="SLAVE BEAST", font=("Segoe UI", 20, "bold")).pack(side="left")
        for label, fn in (("Save As", self.save_as), ("Save", self.save), ("Open", self.open_bank)):
            ttk.Button(top, text=label, command=fn).pack(side="right", padx=3)
        self.file_label = ttk.Label(top, foreground=DIM)
        self.file_label.pack(side="right", padx=12)
        body = ttk.Panedwindow(r, orient="horizontal")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        left, mid, right = (ttk.Frame(body, padding=8) for _ in range(3))
        body.add(left, weight=1); body.add(mid, weight=3); body.add(right, weight=3)
        ttk.Label(left, text="BUTTONS").pack(anchor="w", pady=(0, 8))
        self.buttons = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground=ACCENT,
                                  selectforeground="white", borderwidth=0, highlightthickness=0,
                                  font=("Segoe UI", 11), exportselection=False, height=8, width=19)
        self.buttons.pack(fill="x")
        self.buttons.bind("<<ListboxSelect>>", self.select_button)
        ttk.Label(left, text="Name").pack(anchor="w", pady=(16, 3))
        self.name = ttk.Entry(left)
        self.name.pack(fill="x")
        self.name.bind("<Return>", self.rename)
        self.name.bind("<FocusOut>", self.rename)
        ttk.Label(left, text="Processing rate (Hz)").pack(anchor="w", pady=(12, 3))
        self.rate = ttk.Combobox(left, values=rates_as_text(self.rates), state="readonly", width=12)
        self.rate.pack(fill="x")
        self.rate.bind("<<ComboboxSelected>>", self.change_rate)
        self.trim = tk.BooleanVar(value=True)
        ttk.Checkbutton(left, text="Auto-trim audition", variable=self.trim,
                        command=self.invalidate).pack(anchor="w", pady=(13, 0))

        ttk.Label(mid, text="EFFECT CHAIN").pack(anchor="w", pady=(0, 8))
        self.tree = ttk.Treeview(mid, columns=("effect", "time"), show="headings", selectmode="browse")
        self.tree.heading("effect", text="Input → output")
        self.tree.heading("time", text="Host ms")
        self.tree.column("effect", width=190, minwidth=110)
        self.tree.column("time", width=75, minwidth=65, stretch=False, anchor="e")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select_node)
        bar = ttk.Frame(mid)
        bar.pack(fill="x", pady=6)
        for label, fn in (("↑", lambda:self.move(-1)), ("↓", lambda:self.move(1)),
                          ("Copy", self.duplicate), ("Bypass", self.bypass), ("Delete", self.delete)):
            ttk.Button(bar, text=label, command=fn, width=6).pack(side="left", padx=1)
        add = ttk.Frame(mid)
        add.pack(fill="x")
        self.effect_ids = sorted(self.modules, key=lambda k:(self.modules[k]["category"], title(k)))
        self.kind = ttk.Combobox(add, values=[f"{title(k)}  ·  {self.modules[k]['category']}" for k in self.effect_ids],
                                 state="readonly")
        self.kind.current(0)
        self.kind.pack(side="left", fill="x", expand=True)
        ttk.Button(add, text="+ Add", command=self.add).pack(side="right", padx=(5,0))

        ttk.Label(right, text="PARAMETERS").pack(anchor="w", pady=(0, 8))
        self.inspector = ttk.Frame(right)
        self.inspector.pack(fill="both", expand=True)
        ttk.Separator(right).pack(fill="x", pady=10)
        ttk.Label(right, text="TIMING / BUDGET").pack(anchor="w")
        self.timing = ttk.Label(right, foreground=DIM, justify="left", wraplength=275)
        self.timing.pack(anchor="w", pady=8)
        bottom = ttk.Frame(r, padding=(14, 8))
        bottom.pack(fill="x")
        self.source_label = ttk.Label(bottom, text="No input WAV", foreground=DIM, width=28)
        self.source_label.pack(side="left")
        ttk.Button(bottom, text="Import WAV", command=self.import_wav).pack(side="left", padx=3)
        ttk.Button(bottom, text="Audition", style="Accent.TButton", command=self.audition).pack(side="left", padx=3)
        ttk.Button(bottom, text="Stop", command=self.stop).pack(side="left", padx=3)
        self.export = ttk.Button(bottom, text="Export WAV", command=self.export_wav, state="disabled")
        self.export.pack(side="left", padx=3)
        self.status = ttk.Label(r, text="Offline editor · No ESP connected", padding=(14, 5), foreground=DIM)
        self.status.pack(fill="x")

    def refresh(self):
        selection = self.node_id
        self.buttons.delete(0, "end")
        for b in self.bank["buttons"]:
            self.buttons.insert("end", f"{b['id']+1:02d}   {b['name']}")
        self.buttons.selection_set(self.button_id)
        self.name.delete(0, "end"); self.name.insert(0, self.button["name"])
        self.rate.set(str(self.button["processingSampleRate"]))
        self.file_label.configure(text=(self.bank_path.name if self.bank_path else "Untitled bank") + (" *" if self.dirty else ""))
        self.tree.delete(*self.tree.get_children())
        times = {n["index"]: n["elapsedMs"] for n in self.result["metrics"]["nodes"]} if self.result else {}
        for i, node in enumerate(self.chain):
            self.tree.insert("", "end", iid=str(i), values=(f"{i+1:02d}  {title(node['type'])}" +
                ("  [bypass]" if node.get("bypass") else ""), f"{times[i]:.2f}" if i in times else "—"))
        if selection is not None and selection < len(self.chain):
            self.tree.selection_set(str(selection))
            self.tree.focus(str(selection))
        else:
            self.node_id = None
        self.show_inspector()
        budget = self.bank.get("latencyBudgetMs", 1000)
        message = f"ESP target: {budget:g} ms\nESP measured: not available"
        if self.result:
            m = self.result["metrics"]
            message += (f"\n\nPC DSP: {m['timingMs']['dsp']:.2f} ms"
                        f"\nPC render: {m['timingMs']['total']:.2f} ms"
                        f"\nTrimmed: {m['trimmedSamples']/m['processingRate']:.2f} s"
                        f"\nOutput: {m['outputSamples']/m['outputRate']:.2f} s")
        self.timing.configure(text=message)

    def show_inspector(self):
        for widget in self.inspector.winfo_children():
            widget.destroy()
        if self.node_id is None:
            ttk.Label(self.inspector, text="Select or add an effect.", foreground=DIM).pack(anchor="w")
            return
        node = self.chain[self.node_id]
        ttk.Label(self.inspector, text=title(node["type"]), font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(0, 14))
        self.entries = {}
        for p in self.modules[node["type"]]["parameters"]:
            key = p["id"]
            lo, hi = model.bounds(p, self.button["processingSampleRate"])
            ttk.Label(self.inspector, text=f"{key}  {p['unit']}").pack(anchor="w")
            row = ttk.Frame(self.inspector)
            row.pack(fill="x", pady=(2, 8))
            val = tk.StringVar(value=f"{node[key]:.9g}")
            entry = ttk.Entry(row, textvariable=val, width=12)
            entry.pack(side="left")
            entry.bind("<Return>", lambda _: self.apply_params())
            ttk.Label(row, text=f"{lo:g} … {hi:g}", foreground=DIM).pack(side="left", padx=8)
            self.entries[key] = val
        if self.entries:
            ttk.Button(self.inspector, text="Apply parameters", command=self.apply_params).pack(anchor="w", pady=8)

    def apply_params(self):
        if self.node_id is None or not self.entries:
            return True
        candidate = copy.deepcopy(self.bank)
        node = candidate["buttons"][self.button_id]["chain"][self.node_id]
        try:
            for key, var in self.entries.items():
                node[key] = float(var.get())
            candidate = model.validate(candidate, self.rates, self.modules)
        except (ValueError, TypeError) as err:
            messagebox.showerror("Parameter", str(err), parent=self.root)
            return False
        if candidate != self.bank:
            self.bank = candidate
            self.changed()
        return True

    def select_button(self, _=None):
        sel = self.buttons.curselection()
        if sel and sel[0] != self.button_id:
            self.button_id, self.node_id = sel[0], None
            self.invalidate()

    def select_node(self, _=None):
        sel = self.tree.selection()
        new = int(sel[0]) if sel else None
        if new != self.node_id:
            self.node_id = new
            self.show_inspector()

    def rename(self, _=None):
        name = self.name.get().strip()
        if name and name != self.button["name"]:
            self.button["name"] = name
            self.changed()

    def change_rate(self, _=None):
        rate = int(self.rate.get())
        candidate = copy.deepcopy(self.bank)
        candidate["buttons"][self.button_id]["processingSampleRate"] = rate
        try:
            self.bank = model.validate(candidate, self.rates, self.modules)
        except ValueError as err:
            messagebox.showerror("Processing rate", f"Adjust affected parameters first.\n{err}", parent=self.root)
            self.rate.set(str(self.button["processingSampleRate"]))
            return
        self.changed()

    def changed(self):
        self.dirty = True
        self.invalidate()

    def invalidate(self):
        self.stop()
        self.result = None
        for folder in Path(self.work.name).iterdir():
            shutil.rmtree(folder, ignore_errors=True)
        self.export.configure(state="disabled")
        self.refresh()

    def add(self):
        if len(self.chain) >= model.MAX_NODES:
            self.status.configure(text="Chain limit reached")
            return
        self.chain.append(model.new_node(self.effect_ids[self.kind.current()], self.modules,
                                         self.button["processingSampleRate"]))
        self.node_id = len(self.chain)-1
        self.changed()

    def move(self, delta):
        if self.node_id is None or not 0 <= self.node_id + delta < len(self.chain):
            return
        i = self.node_id; j = i + delta
        self.chain[i], self.chain[j] = self.chain[j], self.chain[i]
        self.node_id = j
        self.changed()

    def duplicate(self):
        if self.node_id is not None and len(self.chain) < model.MAX_NODES:
            self.chain.insert(self.node_id+1, copy.deepcopy(self.chain[self.node_id]))
            self.node_id += 1
            self.changed()

    def bypass(self):
        if self.node_id is not None:
            node = self.chain[self.node_id]
            node["bypass"] = not node.get("bypass", False)
            self.changed()

    def delete(self):
        if self.node_id is not None:
            self.chain.pop(self.node_id)
            self.node_id = min(self.node_id, len(self.chain)-1) if self.chain else None
            self.changed()

    def import_wav(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("WAV audio", "*.wav")])
        if path:
            self.source = Path(path)
            self.source_label.configure(text=self.source.name[:27])
            self.invalidate()

    def audition(self):
        if not self.source:
            self.import_wav()
            if not self.source:
                return
        if not self.apply_params():
            return
        self.invalidate()
        self.sequence += 1
        seq = self.sequence
        folder = Path(self.work.name) / str(seq)
        folder.mkdir()
        output, metrics = folder/"audition.wav", folder/"metrics.json"
        log = folder/"render.log"
        cmd = model.render_command(self.renderer, self.bank, self.button_id, self.source,
                                   output, metrics, trim=self.trim.get())
        try:
            with log.open("wb") as stream:
                self.job = subprocess.Popen(cmd, stdout=stream, stderr=subprocess.STDOUT,
                                            creationflags=model.CREATE_FLAGS)
        except OSError as err:
            self.status.configure(text=str(err))
            return
        self.status.configure(text="Rendering…")
        self.root.after(30, lambda:self.poll(seq, output, metrics, log))

    def poll(self, seq, output, metrics, log):
        if seq != self.sequence or self.job is None:
            return
        rc = self.job.poll()
        if rc is None:
            self.root.after(30, lambda:self.poll(seq, output, metrics, log))
            return
        self.job = None
        if rc:
            self.status.configure(text=log.read_text(encoding="utf-8", errors="replace").strip()[-300:])
            return
        try:
            self.result = {"path": output, "metrics": json.loads(metrics.read_text(encoding="utf-8"))}
            self.refresh()
            self.export.configure(state="normal")
            if os.name == "nt":
                import winsound
                winsound.PlaySound(str(output), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                self.status.configure(text="Audition rendered · Playing")
            else:
                self.status.configure(text="Audition rendered · Export WAV to listen")
        except (OSError, ValueError, RuntimeError) as err:
            self.status.configure(text=str(err))

    def stop(self):
        self.sequence += 1
        if self.job is not None:
            if self.job.poll() is None:
                self.job.kill()
            self.job.wait()
            self.job = None
        if os.name == "nt":
            import winsound
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
        self.status.configure(text="Ready · Offline editor")

    def export_wav(self):
        if not self.result:
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".wav",
                                            filetypes=[("WAV audio", "*.wav")])
        if path:
            try:
                shutil.copyfile(self.result["path"], path)
                self.status.configure(text=f"Exported {Path(path).name}")
            except OSError as err:
                messagebox.showerror("Export", str(err), parent=self.root)

    def confirm_discard(self):
        return not self.dirty or messagebox.askyesno("Unsaved bank", "Discard unsaved changes?", parent=self.root)

    def open_bank(self):
        if not self.confirm_discard():
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Preset bank", "*.json")])
        if not path:
            return
        try:
            bank = model.read_bank(path, self.rates, self.modules)
        except (OSError, ValueError, TypeError) as err:
            messagebox.showerror("Open bank", str(err), parent=self.root)
            return
        self.bank, self.bank_path, self.dirty = bank, Path(path), False
        self.button_id, self.node_id = 0, None
        self.invalidate()

    def save(self):
        if self.bank_path is None:
            return self.save_as()
        self.write_bank(self.bank_path)

    def write_bank(self, path):
        if not self.apply_params():
            return
        try:
            model.save_bank(path, self.bank, self.rates, self.modules)
        except (OSError, ValueError) as err:
            messagebox.showerror("Save bank", str(err), parent=self.root)
            return
        self.bank_path = Path(path)
        self.dirty = False
        self.refresh()

    def save_as(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                          filetypes=[("Preset bank", "*.json")])
        if path:
            self.write_bank(path)

    def close(self):
        if self.confirm_discard():
            self.stop()
            self.work.cleanup()
            self.root.destroy()


def rates_as_text(rates):
    return [str(rate) for rate in rates]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renderer", default=model.find_renderer())
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    renderer = args.renderer
    if not renderer:
        renderer = filedialog.askopenfilename(title="Locate slave-beast-render.exe", parent=root)
    if not renderer:
        root.destroy()
        return
    try:
        rates, modules = model.catalog(renderer)
        Editor(root, renderer, rates, modules)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as err:
        messagebox.showerror("SLAVE BEAST", str(err), parent=root)
        root.destroy()
        return
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
