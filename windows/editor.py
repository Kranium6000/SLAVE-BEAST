"""SLAVE BEAST — offline desktop chain editor (Python 3.10+)."""
import argparse
import copy
import json
import os
import random
import queue
import threading
import webbrowser
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import capture
import audio_import
import model
import modulation
import paths
import updater
from version import APP_VERSION

BG = "#111318"
PANEL = "#191c23"
SURFACE = "#232731"
BORDER = "#303541"
FG = "#e7e9ed"
DIM = "#9ca4b3"
ACCENT = "#b93c4e"
WET = "#ed7787"
DRY = "#86b6bb"
FONT = "Segoe UI"
NAMES = {"gain":"Gain", "reverse":"Reverse", "ring":"Ring Mod", "echo":"Echo",
         "rate":"Varispeed", "crop":"Crop", "lowpass":"Low-pass", "highpass":"High-pass",
         "allpass":"All-pass", "peakEq":"Peak EQ", "waveshape":"Waveshaper", "normalize":"Normalize",
         "repeat":"Repeat", "stutter":"Stutter", "slice":"Slice", "shuffle":"Shuffle", "pingPong":"Ping-pong",
         "hardClip":"Hard Clip","bitcrusher":"Bitcrusher","rateReduce":"Rate Reducer",
         "wavefolder":"Wavefolder","rectifier":"Rectifier","slew":"Slew Limiter",
         "chebyshev":"Chebyshev","bias":"Bias","bandpass":"Band-pass","notch":"Notch",
         "lowShelf":"Low Shelf","highShelf":"High Shelf","dcBlock":"DC Block",
         "tremolo":"Tremolo","chorus":"Chorus","vibrato":"Vibrato","flanger":"Flanger",
         "phaser":"Phaser","comb":"Comb","diffusion":"Diffusion","reverb":"Reverb",
         "gate":"Gate","compressor":"Compressor","limiter":"Limiter","transient":"Transient Shaper","fade":"Fade",
         "timeStretch":"Granular Stretch","pitchShift":"Granular Pitch","grainCloud":"Grain Cloud","grainFreeze":"Grain Freeze",
         "paulStretch":"Paulstretch","spectralFreeze":"Spectral Freeze","spectralSmear":"Spectral Smear","formantShift":"Formant Shift","wsola":"WSOLA Time/Pitch","phaseVocoder":"Phase Vocoder","eventShuffle":"Event Shuffle","eventRepeat":"Event Repeat","eventStutter":"Event Stutter","eventReverse":"Event Reverse"}
LABELS = {"frequencyHz":"Frequency", "gainDb":"Gain", "q":"Q", "delayMs":"Delay",
          "ratio":"Ratio", "start":"Start", "end":"End", "drive":"Drive", "feedback":"Feedback",
          "coefficient":"Coefficient", "mix":"Mix", "peak":"Peak", "gain":"Gain", "passes":"Passes", "decay":"Decay per pass",
          "fadeMs":"Edge fade", "sliceMs":"Slice length", "repeats":"Repeats",
          "seed":"Seed", "divisions":"Divisions", "index":"Slice index","bits":"Bit depth","targetHz":"Hold rate","bias":"Bias",
          "fullWave":"Full-wave blend","riseMs":"Rise time","order":"Harmonic order",
          "offset":"Offset","depth":"Depth","depthMs":"Depth","size":"Room size",
          "decaySeconds":"Decay","thresholdDb":"Threshold","attackMs":"Attack",
          "releaseMs":"Release","amount":"Amount","fadeInMs":"Fade in","fadeOutMs":"Fade out",
          "grainMs":"Grain length","pitchRatio":"Pitch ratio","semitones":"Semitones","spreadMs":"Position spread",
          "position":"Source position","durationSeconds":"Duration","windowMs":"FFT window","smear":"Spectral blur","decayMs":"Decay","transientReset":"Transient reset","sensitivity":"Onset sensitivity","minSliceMs":"Min. slice length"}


def title(kind):
    return NAMES.get(kind, kind)


def fmt(value):
    return f"{value:.6g}"


class Waves(tk.Canvas):
    """Two true min/max envelopes on a shared time axis; fixed full-scale amplitude."""
    def __init__(self, parent):
        super().__init__(parent, height=160, bg=PANEL, highlightthickness=0)
        self.input = None
        self.output = None
        self.bind("<Configure>", lambda _: self.draw())

    def draw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 100 or height < 80:
            return
        left, right = 95, width - 18
        usable = right - left
        span = max(self.input["duration"] if self.input else 0,
                   self.output["duration"] if self.output else 0, .001)
        track = (height - 29) / 2
        for index, (label, data, color) in enumerate((
                ("INPUT", self.input, DRY), ("WET", self.output, WET))):
            y = 5 + track * index
            center = y + track / 2
            amplitude = max(2, track / 2 - 7)
            self.create_rectangle(left, y, right, y+track-4, fill=BG, outline="")
            self.create_text(12, center-8, text=label, anchor="w", fill=color, font=(FONT,10,"bold"))
            self.create_text(12, center+10, text=f"{data['duration']:.2f} s" if data else "—",
                             anchor="w", fill=DIM, font=(FONT,9))
            if data and index == 0 and data.get("trim") is not None:
                start, end = data["trim"]
                a = left + usable * max(0, min(span, start)) / span
                b = left + usable * max(0, min(span, end)) / span
                x_end = left + usable * data["duration"] / span
                self.create_rectangle(left, y, a, y+track-4, fill="#39252e", outline="")
                self.create_rectangle(b, y, x_end, y+track-4, fill="#39252e", outline="")
            self.create_line(left, center, right, center, fill=BORDER)
            if not data:
                self.create_text(left+14, center, anchor="w", fill=DIM, text="No audio")
                continue
            points = data["envelope"]
            extent = usable * data["duration"] / span
            for i, (low, high) in enumerate(points):
                x = left + extent * (i+.5) / max(len(points), 1)
                lo, hi = max(-1, min(1, low)), max(-1, min(1, high))
                self.create_line(x, center-amplitude*hi, x, center-amplitude*lo, fill=color,
                                 width=max(1, min(3, extent / max(len(points), 1))))
            if index==0:
                for t in data.get("events",[]):
                    if 0<t<data["duration"]:
                        pos=left+usable*t/span
                        self.create_line(pos,y+2,pos,y+track-6,fill="#d5aa67",dash=(3,2))
        if self.input or self.output:
            for i in range(6):
                x = left + usable*i/5
                self.create_line(x, height-21, x, height-17, fill=DIM)
                self.create_text(x, height-8, text=f"{span*i/5:.2f}", fill=DIM,
                                 anchor="e" if i == 5 else ("w" if i == 0 else "center"),
                                 font=(FONT,8))
            self.create_text(12,height-8,text="seconds",anchor="w",fill=DIM,font=(FONT,8))


class Editor:
    def __init__(self, root, renderer, rates, modules):
        self.root, self.renderer, self.rates, self.modules = root, renderer, rates, modules
        self.bank = model.read_bank(model.ROOT / "docs" / "PRESET_EXAMPLE.json", rates, modules)
        self.settings = paths.read_settings()
        self.bank_path = None
        recent = self.settings.get("lastBank")
        if isinstance(recent, str):
            try:
                self.bank = model.read_bank(Path(recent), rates, modules)
                self.bank_path = Path(recent)
            except (OSError, ValueError, TypeError):
                pass
        self.saved = copy.deepcopy(self.bank)
        self.update_queue = queue.Queue()
        self.update_release = None
        self.update_busy = False
        self.update_installer = None
        self.history = model.History()
        self.edit_group = None
        self.button_id, self.node_id = 0, None
        self.source = None
        self.original_source = None
        self.import_job = None
        self.import_queue = queue.Queue()
        self.import_cancel = threading.Event()
        self.import_count = 0
        self.input_view = None
        self.result = None
        self.job = None
        self.generation = 0
        self.pending = None
        self.play_when_ready = None
        self.play_timer = None
        self.playing = False
        self.recorder = None
        self.device = None
        self.device_name = "Default microphone"
        self.work = tempfile.TemporaryDirectory(prefix="slave-beast-")
        self.render_root = Path(self.work.name) / "renders"
        self.render_root.mkdir()
        self.capture_path = Path(self.work.name) / "recording.wav"
        self.refreshing = False
        self.parameter_controls = {}
        self.drag_origin = None
        self.build()
        self.refresh()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if paths.FROZEN:
            self.root.after(1200, lambda: self.check_updates(automatic=True))

    @property
    def button(self):
        return self.bank["buttons"][self.button_id]

    @property
    def chain(self):
        return self.button["chain"]

    @property
    def dirty(self):
        return self.bank != self.saved

    def build(self):
        r = self.root
        r.title(f"SLAVE BEAST {APP_VERSION} — Chain Editor")
        if os.name == "nt":
            icon = paths.RESOURCES / "assets" / "slave-beast.ico"
            if icon.is_file():
                try:
                    r.iconbitmap(default=str(icon))
                except tk.TclError:
                    pass
        r.geometry("1280x850")
        r.minsize(1050, 780)
        r.configure(bg=BG)
        style = ttk.Style(r)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=SURFACE,
                        bordercolor=BORDER, troughcolor=BG, font=(FONT,10))
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("Dim.TLabel", background=PANEL, foreground=DIM)
        style.configure("TButton", background=SURFACE, padding=(12,7), relief="flat", borderwidth=0)
        style.map("TButton", background=[("active", "#343b49"), ("disabled", PANEL)],
                  foreground=[("disabled", "#636b78")])
        style.configure("Accent.TButton", background=ACCENT, foreground="white")
        style.map("Accent.TButton", background=[("active", "#d34b60"), ("disabled", PANEL)])
        style.configure("TCheckbutton", background=PANEL, padding=4)
        style.configure("TCombobox", selectbackground=SURFACE, selectforeground=FG)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
        style.configure("TEntry", insertcolor=FG, padding=5)
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        rowheight=36, borderwidth=0)
        style.map("Treeview", background=[("selected", "#4b2a38")])
        style.configure("Treeview.Heading", background=SURFACE, foreground=DIM, relief="flat")
        style.configure("Horizontal.TScale", background=PANEL, troughcolor=SURFACE, sliderlength=18)
        r.option_add("*TCombobox*Listbox.background", SURFACE)
        r.option_add("*TCombobox*Listbox.foreground", FG)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

        top = ttk.Frame(r, padding=(18,12))
        top.pack(fill="x")
        ttk.Label(top, text="SLAVE BEAST", font=(FONT,21,"bold")).pack(side="left")
        self.file_label = ttk.Label(top, foreground=DIM)
        self.file_label.pack(side="left", padx=20)
        for label, fn in (("Save As", self.save_as), ("Save", self.save), ("Open", self.open_bank)):
            ttk.Button(top, text=label, command=fn).pack(side="right", padx=3)
        self.redo_button = ttk.Button(top, text="Redo", command=self.redo)
        self.redo_button.pack(side="right", padx=3)
        self.undo_button = ttk.Button(top, text="Undo", command=self.undo)
        self.undo_button.pack(side="right", padx=3)

        body = ttk.Frame(r)
        body.pack(fill="both", expand=True, padx=16, pady=(0,12))
        body.columnconfigure(0, minsize=194, weight=0)
        body.columnconfigure(1, minsize=390, weight=2)
        body.columnconfigure(2, minsize=310, weight=1)
        body.rowconfigure(0, weight=1)
        left, mid, right = [ttk.Frame(body, style="Panel.TFrame", padding=14) for _ in range(3)]
        for col, frame in enumerate((left,mid,right)):
            frame.grid(row=0,column=col,sticky="nsew",padx=(0,9) if col<2 else 0)

        self.heading(left, "Presets")
        self.buttons = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground="#4b2a38",
                                  selectforeground="white", borderwidth=0, highlightthickness=0,
                                  activestyle="none", font=(FONT,11), exportselection=False,
                                  height=6, width=19)
        self.buttons.pack(fill="x", pady=(1,12), ipady=7)
        self.buttons.bind("<<ListboxSelect>>", self.select_button)
        ttk.Label(left, text="Preset name", style="Dim.TLabel").pack(anchor="w",pady=(3,4))
        self.name = ttk.Entry(left)
        self.name.pack(fill="x")
        self.name.bind("<Return>", self.rename)
        self.name.bind("<FocusOut>", self.rename)
        ttk.Label(left, text="Processing rate", style="Dim.TLabel").pack(anchor="w",pady=(14,4))
        self.rate = ttk.Combobox(left, values=[f"{n/1000:g} kHz" for n in self.rates],
                                 state="readonly", width=13)
        self.rate.pack(fill="x")
        self.rate.bind("<<ComboboxSelected>>", self.change_rate)
        self.trim = tk.BooleanVar(value=True)
        ttk.Checkbutton(left, text="Auto-trim silence", variable=self.trim,
                        command=self.invalidate).pack(anchor="w",pady=(12,0))

        head = ttk.Frame(mid, style="Panel.TFrame")
        head.pack(fill="x", pady=(0,10))
        ttk.Label(head,text="Effect chain",font=(FONT,13,"bold"),style="Panel.TLabel").pack(side="left")
        self.chain_count = ttk.Label(head,style="Dim.TLabel")
        self.chain_count.pack(side="right")
        self.effect_ids = sorted(self.modules, key=lambda k:(self.modules[k]["category"],title(k)))
        add = ttk.Frame(mid,style="Panel.TFrame")
        add.pack(fill="x",pady=(0,8))
        self.kind = ttk.Combobox(add,values=[f"{title(k)}  ·  {self.modules[k]['category']}" for k in self.effect_ids],
                                 state="readonly")
        self.kind.current(0)
        self.kind.pack(side="left",fill="x",expand=True)
        ttk.Button(add,text="+ Add effect",command=self.add).pack(side="right",padx=(7,0))
        stack = ttk.Frame(mid,style="Panel.TFrame")
        stack.pack(fill="both",expand=True)
        self.tree = ttk.Treeview(stack,columns=("state","effect","time"),show="headings",selectmode="browse")
        self.tree.heading("state",text="On")
        self.tree.heading("effect",text="Effect")
        self.tree.heading("time",text="PC ms")
        self.tree.column("state",width=45,minwidth=38,stretch=False,anchor="center")
        self.tree.column("effect",width=180,minwidth=100)
        self.tree.column("time",width=72,minwidth=55,stretch=False,anchor="e")
        self.tree.tag_configure("bypassed", foreground="#77808e")
        self.tree.pack(side="left",fill="both",expand=True)
        scroll = ttk.Scrollbar(stack,orient="vertical",command=self.tree.yview)
        scroll.pack(side="right",fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>",self.select_node)
        self.tree.bind("<ButtonPress-1>",self.drag_start)
        self.tree.bind("<ButtonRelease-1>",self.drag_end)
        self.tree.bind("<Delete>",lambda _:self.delete())
        bar = ttk.Frame(mid,style="Panel.TFrame")
        bar.pack(fill="x",pady=(9,0))
        for label, fn in (("↑",lambda:self.move(-1)),("↓",lambda:self.move(1)),
                          ("Duplicate",self.duplicate),("Bypass",self.bypass),("Delete",self.delete)):
            ttk.Button(bar,text=label,command=fn,padding=(7,6)).pack(side="left",padx=(0,4))
        ttk.Label(mid,text="Auto-trim → FX chain → peak limit",style="Dim.TLabel").pack(anchor="w",pady=(8,0))

        self.heading(right,"Parameters")
        self.inspector = ttk.Frame(right,style="Panel.TFrame")
        self.inspector.pack(fill="both",expand=True)
        ttk.Separator(right).pack(fill="x",pady=8)
        self.heading(right,"DSP budget")
        self.timing = ttk.Label(right,style="Dim.TLabel",justify="left",wraplength=280)
        self.timing.pack(anchor="w",pady=(0,4))

        dock = ttk.Frame(r,style="Panel.TFrame",padding=(14,10))
        dock.pack(fill="x",padx=16,pady=(0,8))
        controls = ttk.Frame(dock,style="Panel.TFrame")
        controls.pack(fill="x",pady=(0,7))
        self.record_button = ttk.Button(controls,text="● Record",style="Accent.TButton",command=self.toggle_record)
        self.record_button.pack(side="left",padx=(0,4))
        ttk.Button(controls,text="Mic…",command=self.choose_mic).pack(side="left",padx=(0,8))
        self.import_button = ttk.Button(controls,text="Import audio",command=self.import_audio)
        self.import_button.pack(side="left",padx=(0,8))
        self.source_label = ttk.Label(controls,text="No input",style="Dim.TLabel")
        self.source_label.pack(side="left",fill="x",expand=True)
        self.dry_button = ttk.Button(controls,text="▶ Pre-FX",command=lambda:self.audition("dry"))
        self.dry_button.pack(side="left",padx=3)
        self.wet_button = ttk.Button(controls,text="▶ Wet",style="Accent.TButton",command=lambda:self.audition("wet"))
        self.wet_button.pack(side="left",padx=3)
        ttk.Button(controls,text="■ Stop",command=self.stop).pack(side="left",padx=3)
        self.export = ttk.Button(controls,text="Export WAV",command=self.export_wav,state="disabled")
        self.export.pack(side="left",padx=(3,0))
        self.waves = Waves(dock)
        self.waves.pack(fill="x")
        options = ttk.Frame(dock,style="Panel.TFrame")
        options.pack(fill="x",pady=(3,0))
        self.auto = tk.BooleanVar(value=True)
        self.replay = tk.BooleanVar(value=False)
        ttk.Checkbutton(options,text="Auto-render edits",variable=self.auto,command=self.auto_changed).pack(side="left")
        ttk.Checkbutton(options,text="Replay after render",variable=self.replay).pack(side="left",padx=10)
        ttk.Label(options,text="Space  Play / Stop  ·  Ctrl+Z  Undo",style="Dim.TLabel").pack(side="right")
        self.status = ttk.Label(r,text="Offline · ESP not connected",padding=(16,2),foreground=DIM)
        self.status.pack(fill="x",pady=(0,5))
        footer = ttk.Frame(r,padding=(16,0,16,5))
        footer.pack(fill="x")
        ttk.Label(footer,text=f"v{APP_VERSION}",foreground=DIM).pack(side="left")
        self.update_button = ttk.Button(footer,text="Check for updates",command=self.update_clicked)
        self.update_button.pack(side="right")
        r.bind("<Control-s>",lambda _: self.save())
        r.bind("<Control-Shift-S>",lambda _: self.save_as())
        r.bind("<Control-z>",lambda _: self.undo())
        r.bind("<Control-y>",lambda _: self.redo())
        r.bind("<space>",self.space)

    def remember(self):
        try:
            self.settings["lastBank"] = str(self.bank_path.resolve()) if self.bank_path else None
            paths.write_settings(self.settings)
        except OSError:
            pass  # Saving the bank itself is independent of preferences.

    def update_clicked(self):
        if not paths.FROZEN:
            webbrowser.open(updater.RELEASES_URL)
            return
        if self.update_busy:
            return
        if self.update_installer is not None:
            self.install_update()
        elif self.update_release is not None:
            if messagebox.askyesno("Update available",
                    f"Download SLAVE BEAST {self.update_release.version}? You can keep editing while it downloads.",
                    parent=self.root):
                self.start_update_task("download")
        else:
            self.check_updates()

    def check_updates(self, automatic=False):
        if not self.update_busy:
            self.start_update_task("check", automatic)

    def start_update_task(self, action, automatic=False):
        self.update_busy = True
        self.update_button.configure(state="disabled",text="Checking…" if action=="check" else "Downloading…")
        release = self.update_release
        def worker():
            try:
                if action=="check":
                    result = updater.check()
                else:
                    paths.UPDATES.mkdir(parents=True,exist_ok=True)
                    result = updater.download(release, paths.UPDATES)
                self.update_queue.put((True,result))
            except Exception as err:
                self.update_queue.put((False,str(err)))
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,lambda:self.poll_update(action,automatic))

    def poll_update(self, action, automatic):
        try:
            ok,result = self.update_queue.get_nowait()
        except queue.Empty:
            self.root.after(100,lambda:self.poll_update(action,automatic))
            return
        self.update_busy = False
        self.update_button.configure(state="normal",text="Check for updates")
        if not ok:
            if not automatic:
                messagebox.showwarning("Update",f"Could not {action} update:\n{result}",parent=self.root)
            return
        if action=="check":
            self.update_release = result
            if result is None:
                if not automatic:
                    messagebox.showinfo("Update","You are running the latest release.",parent=self.root)
            else:
                self.update_button.configure(text=f"Update to {result.version}")
        else:
            self.update_installer = result
            self.update_button.configure(text="Install update")
            self.install_update()

    def install_update(self):
        if self.recorder is not None:
            messagebox.showinfo("Update","Finish the recording first.",parent=self.root)
            return
        for key in list(self.parameter_controls):
            self.commit_entry(key)
        self.rename()
        if self.dirty:
            if not messagebox.askyesno("Save changes","Save your preset bank before installing?",parent=self.root):
                return
            self.save()
            if self.dirty:
                return
        if not messagebox.askyesno("Install update",
                "Close the editor and launch the verified installer? Temporary audio previews will be cleared.",
                parent=self.root):
            return
        try:
            subprocess.Popen([str(self.update_installer)],cwd=str(self.update_installer.parent))
        except OSError as err:
            messagebox.showerror("Update",str(err),parent=self.root)
            return
        self.shutdown()

    def heading(self,parent,text):
        ttk.Label(parent,text=text,font=(FONT,13,"bold"),style="Panel.TLabel").pack(anchor="w",pady=(0,10))

    def status_text(self,text):
        self.status.configure(text=text)

    def refresh(self):
        self.refreshing = True
        self.buttons.delete(0,"end")
        for b in self.bank["buttons"]:
            self.buttons.insert("end",f"  {b['id']+1:02d}   {b['name']}")
        self.buttons.selection_set(self.button_id)
        self.name.delete(0,"end")
        self.name.insert(0,self.button["name"])
        self.rate.current(self.rates.index(self.button["processingSampleRate"]))
        self.tree.delete(*self.tree.get_children())
        for i,node in enumerate(self.chain):
            self.tree.insert("","end",iid=str(i),values=("○" if node.get("bypass") else "●",
                f"{i+1:02d}   {title(node['type'])}"+("  ~" if node.get("modulation") else ""),"—"),tags=("bypassed",) if node.get("bypass") else ())
        if self.node_id is not None and 0 <= self.node_id < len(self.chain):
            self.tree.selection_set(str(self.node_id))
            self.tree.see(str(self.node_id))
        else:
            self.node_id = None
        self.refreshing = False
        self.show_inspector()
        self.refresh_info()

    def refresh_info(self):
        self.file_label.configure(text=(self.bank_path.name if self.bank_path else "Untitled bank") +
                                  ("  •" if self.dirty else ""))
        self.undo_button.configure(state="normal" if self.history.past else "disabled")
        self.redo_button.configure(state="normal" if self.history.future else "disabled")
        self.chain_count.configure(text=f"{len(self.chain)} effects")
        metrics = self.result["metrics"] if self.result else None
        times = {n["index"]:n["elapsedMs"] for n in metrics["nodes"]} if metrics else {}
        for i in range(len(self.chain)):
            if self.tree.exists(str(i)):
                self.tree.set(str(i),"time",f"{times[i]:.2f}" if i in times else "—")
        text = f"ESP target    {self.bank.get('latencyBudgetMs',1000):g} ms\nESP measured    —"
        if metrics:
            text += (f"\nPC DSP    {metrics['timingMs']['dsp']:.2f} ms"
                     f"\nPC full render    {metrics['timingMs']['total']:.2f} ms"
                     f"\nTrimmed    {metrics['trimmedSamples']/metrics['processingRate']:.2f} s")
            scratch=max((node.get("scratchSamples",0) for node in metrics["nodes"]),default=0)
            if scratch:
                text += f"  ·  Scratch {scratch*4/1024:.1f} KiB"
            fft_frames=sum(n.get("fftForwardFrames",0)+n.get("fftInverseFrames",0) for n in metrics["nodes"])
            if fft_frames:text+=f"\nFFT passes    {fft_frames}"
            alignment=sum(n.get("wsolaComparisons",0) for n in metrics["nodes"])
            if alignment:text+=f"\nWSOLA comparisons    {alignment:,}"
            event_nodes=[n for n in metrics["nodes"] if n.get("eventSlices",0)]
            if event_nodes:text+=f"\nEvent slices    {sum(n['eventSlices'] for n in event_nodes)}"
            if metrics.get("tailRequestedSamples",0):
                text += f"  ·  Tail {metrics['tailSamples']/metrics['processingRate']:.2f} s"
        self.timing.configure(text=text)
        # Only the first active node's map corresponds to the raw input
        # waveform (plus trim offset). Later nodes report counts but cannot
        # truthfully overlay their post-effect coordinates on the raw take.
        self.waves.input = dict(self.input_view) if self.input_view else None
        if self.waves.input is not None and metrics and metrics["nodes"]:
            first=metrics["nodes"][0]
            boundaries=first.get("eventBoundaries",[])
            if boundaries:
                self.waves.input["events"]=[(metrics["trimFirst"]+k)/metrics["processingRate"] for k in boundaries[1:-1]]
        self.waves.output = ({"duration":metrics["outputSamples"]/metrics["outputRate"],
                              "envelope":metrics["outputEnvelope"]} if metrics else None)
        self.waves.draw()
        self.export.configure(state="normal" if self.result else "disabled")

    def show_inspector(self):
        previous = self.refreshing
        self.refreshing = True
        self.parameter_controls = {}
        self.parameter_limits = {}
        self.fft_info = None
        for widget in self.inspector.winfo_children():
            widget.destroy()
        self.refreshing = previous
        if self.node_id is None:
            ttk.Label(self.inspector,text="Select an effect to edit it.",style="Dim.TLabel").pack(anchor="w")
            return
        node = self.chain[self.node_id]
        ttk.Label(self.inspector,text=title(node["type"]),font=(FONT,18,"bold"),
                  style="Panel.TLabel").pack(anchor="w")
        module = self.modules[node["type"]]
        ttk.Label(self.inspector,text=module["category"].title()+("  ·  Bypassed" if node.get("bypass") else ""),
                  style="Dim.TLabel").pack(anchor="w",pady=(1,10))
        if not module["parameters"]:
            ttk.Label(self.inspector,text="No adjustable parameters.",style="Dim.TLabel").pack(anchor="w")
        for p in module["parameters"]:
            key = p["id"]
            lo,hi = model.bounds(p,self.button["processingSampleRate"],node)
            log = p["unit"] in ("Hz","ms") and lo>0 and hi/lo>20
            frame = ttk.Frame(self.inspector,style="Panel.TFrame")
            frame.pack(fill="x",pady=(0,11))
            row = ttk.Frame(frame,style="Panel.TFrame")
            row.pack(fill="x")
            ttk.Label(row,text=LABELS.get(key,key),style="Panel.TLabel").pack(side="left")
            ttk.Label(row,text=p["unit"],style="Dim.TLabel").pack(side="right",padx=(4,0))
            value = tk.StringVar(value=fmt(node[key]))
            entry = ttk.Entry(row,textvariable=value,width=9)
            entry.pack(side="right")
            entry.bind("<Return>",lambda _,k=key,v=value:self.commit_entry(k,v))
            entry.bind("<FocusOut>",lambda _,k=key,v=value:self.commit_entry(k,v))
            pos = tk.DoubleVar(value=model.slider_position(node[key],lo,hi,log))
            slider = ttk.Scale(frame,from_=0,to=1,variable=pos,orient="horizontal")
            slider.pack(fill="x",pady=(3,1))
            self.parameter_controls[key] = (p,value,pos,lo,hi,log)
            slider.configure(command=lambda x,k=key:self.slide(k,float(x)))
            slider.bind("<ButtonPress-1>",lambda _:self.end_group(),add="+")
            slider.bind("<ButtonRelease-1>",lambda _:self.end_group(),add="+")
            limits = ttk.Frame(frame,style="Panel.TFrame")
            limits.pack(fill="x")
            ttk.Label(limits,text=fmt(lo),style="Dim.TLabel").pack(side="left")
            max_label=ttk.Label(limits,text=fmt(hi),style="Dim.TLabel")
            max_label.pack(side="right")
            self.parameter_limits[key]=max_label
            reset=ttk.Button(limits,text="Reset",padding=(4,0),
                       command=lambda k=key:self.reset_param(k))
            reset.pack(side="right",padx=10)
            if p.get("modulatable"):
                enabled=key in node.get("modulation",{})
                ttk.Button(limits,text="Mod ✓" if enabled else "Mod…",padding=(5,0),
                           command=lambda k=key:self.edit_mod(k)).pack(side="right")
                if enabled:
                    entry.configure(state="disabled");slider.configure(state="disabled");reset.configure(state="disabled")
                    source=node["modulation"][key]["source"]
                    ttk.Label(frame,text=f"Automated · {source}",style="Dim.TLabel").pack(anchor="w")
            if key=="seed":
                ttk.Button(limits,text="Reroll",padding=(4,0),
                           command=self.reroll_seed).pack(side="right")

        if module["category"]=="spectral" or node["type"]=="wsola":
            self.fft_info=ttk.Label(self.inspector,style="Dim.TLabel",wraplength=275)
            self.fft_info.pack(anchor="w",pady=(4,0))
            self.update_fft_info()

    def update_fft_info(self):
        if self.fft_info is None or self.node_id is None:return
        node=self.chain[self.node_id]
        rate=self.button["processingSampleRate"]
        if node["type"]=="wsola":
            self.fft_info.configure(text=f"Grain {node['grainMs']:.1f} ms · ~{2000/node['grainMs']:.1f} frames/s")
            return
        if "windowMs" not in node:return
        size=model.fft_window_samples(node["windowMs"],rate)
        frames=(4 if node["type"]=="phaseVocoder" else 2)*rate/size
        self.fft_info.configure(text=f"FFT {size} · {1000*size/rate:.1f} ms · {frames:.1f} frames/s")

    def edit_mod(self,key):
        if self.node_id is None or key not in self.parameter_controls:return
        p,_,_,lo,hi,_=self.parameter_controls[key]
        node=self.chain[self.node_id]
        old=node.get("modulation",{}).get(key)
        accepted,lane=modulation.edit_lane(self.root,LABELS.get(key,key),old,node[key],lo,hi,p["unit"])
        if not accepted or old==lane:return
        self.snapshot()
        lanes=node.setdefault("modulation",{})
        if lane is None:lanes.pop(key,None)
        else:lanes[key]=lane
        if not lanes:node.pop("modulation",None)
        self.invalidate()
        self.refresh()

    def end_group(self):
        self.edit_group = None

    def snapshot(self,group=None):
        now = time.monotonic()
        if group is None or self.edit_group is None or self.edit_group[0]!=group or now-self.edit_group[1]>.6:
            self.history.push(self.bank)
        self.edit_group = (group,now) if group is not None else None

    def set_parameter(self,key,value,group=None):
        if self.refreshing or self.node_id is None or key not in self.parameter_controls:
            return False
        p,var,pos,lo,hi,log = self.parameter_controls[key]
        node = self.chain[self.node_id]
        try:
            value=model.parameter_value(p,value,lo,hi)
            if node["type"]=="crop" and ((key=="start" and value>=node["end"]) or
                                         (key=="end" and value<=node["start"])):
                raise ValueError("Crop start must precede end")
        except ValueError as err:
            self.status_text(str(err))
            var.set(fmt(node[key]))
            pos.set(model.slider_position(node[key],lo,hi,log))
            return False
        if value != node[key]:
            self.snapshot(group)
            node[key]=value
            if node["type"]=="slice" and key=="divisions":
                node["index"]=min(node["index"],value)
                ip,iv,ipos,ilo,_,ilog=self.parameter_controls["index"]
                _,ihi=model.bounds(ip,self.button["processingSampleRate"],node)
                self.parameter_controls["index"]=(ip,iv,ipos,ilo,ihi,ilog)
                self.parameter_limits["index"].configure(text=fmt(ihi))
                iv.set(fmt(node["index"]))
                ipos.set(model.slider_position(node["index"],ilo,ihi,ilog))
            self.invalidate()
            if key in ("windowMs","grainMs"):self.update_fft_info()
        var.set(fmt(node[key]))
        pos.set(model.slider_position(node[key],lo,hi,log))
        return True

    def slide(self,key,position):
        if self.refreshing or key not in self.parameter_controls or self.node_id is None:
            return
        p,_,_,lo,hi,log = self.parameter_controls[key]
        value = model.slider_value(position,lo,hi,log)
        value = round(value) if p.get("integer") else float(fmt(value))
        value = max(lo,min(hi,value))
        self.set_parameter(key,value,(self.button_id,self.node_id,key))

    def commit_entry(self,key,expected=None):
        if self.refreshing or key not in self.parameter_controls or self.node_id is None:
            return
        _,var,_,_,_,_ = self.parameter_controls[key]
        if expected is not None and var is not expected:
            return
        if var.get()==fmt(self.chain[self.node_id][key]):
            return
        try:
            value=float(var.get())
        except ValueError:
            self.status_text("Enter a numeric parameter value")
            var.set(fmt(self.chain[self.node_id][key]))
            return
        self.set_parameter(key,value)

    def reroll_seed(self):
        if "seed" not in self.parameter_controls:
            return
        _,_,_,lo,hi,_=self.parameter_controls["seed"]
        old=int(self.chain[self.node_id]["seed"])
        if hi>lo:
            new=random.randrange(int(lo),int(hi))
            self.set_parameter("seed", new+1 if new>=old else new)

    def reset_param(self,key):
        p,_,_,lo,hi,_ = self.parameter_controls[key]
        self.set_parameter(key,max(lo,min(hi,p["default"])))

    def select_button(self,_=None):
        if self.refreshing:
            return
        sel=self.buttons.curselection()
        if sel and sel[0]!=self.button_id:
            self.end_group()
            self.button_id,self.node_id=sel[0],None
            self.invalidate()
            self.refresh()

    def select_node(self,_=None):
        if self.refreshing:
            return
        sel=self.tree.selection()
        new=int(sel[0]) if sel else None
        if new!=self.node_id:
            self.end_group()
            self.node_id=new
            self.show_inspector()

    def rename(self,_=None):
        if self.refreshing:
            return
        name=self.name.get().strip()
        if name and name!=self.button["name"]:
            self.snapshot()
            self.button["name"]=name
            self.refresh()

    def change_rate(self,_=None):
        rate=self.rates[self.rate.current()]
        candidate=copy.deepcopy(self.bank)
        new=candidate["buttons"][self.button_id]
        new["processingSampleRate"]=rate
        # Sampling-rate reduction must not leave frequency parameters outside Nyquist.
        clipped=0
        for node in new["chain"]:
            for p in self.modules[node["type"]]["parameters"]:
                lo,hi=model.bounds(p,rate)
                old=node[p["id"]]
                node[p["id"]]=max(lo,min(hi,old))
                clipped+=old!=node[p["id"]]
                clipped+=model.clip_modulation(node,p["id"],lo,hi)
        if candidate!=self.bank:
            self.snapshot()
            self.bank=model.validate(candidate,self.rates,self.modules)
            self.invalidate()
            self.refresh()
            if clipped:
                self.status_text(f"Adjusted {clipped} frequency parameter(s) to fit new rate · Undo available")

    def add(self):
        if len(self.chain)>=model.MAX_NODES:
            return
        self.snapshot()
        i=self.node_id+1 if self.node_id is not None else len(self.chain)
        self.chain.insert(i,model.new_node(self.effect_ids[self.kind.current()],self.modules,
                                          self.button["processingSampleRate"]))
        self.node_id=i
        self.chain_changed()

    def chain_changed(self):
        self.invalidate()
        self.refresh()

    def move(self,delta):
        if self.node_id is not None:
            self.reorder(self.node_id,self.node_id+delta)

    def reorder(self,start,end):
        if start==end or not (0<=start<len(self.chain) and 0<=end<len(self.chain)):
            return
        self.snapshot()
        self.chain.insert(end,self.chain.pop(start))
        self.node_id=end
        self.chain_changed()

    def drag_start(self,event):
        row=self.tree.identify_row(event.y)
        self.drag_origin=(int(row),event.y) if row else None

    def drag_end(self,event):
        origin=self.drag_origin
        self.drag_origin=None
        row=self.tree.identify_row(event.y)
        if origin and row and abs(event.y-origin[1])>9:
            self.reorder(origin[0],int(row))
            return "break"

    def duplicate(self):
        if self.node_id is not None and len(self.chain)<model.MAX_NODES:
            self.snapshot()
            self.chain.insert(self.node_id+1,copy.deepcopy(self.chain[self.node_id]))
            self.node_id+=1
            self.chain_changed()

    def bypass(self):
        if self.node_id is not None:
            self.snapshot()
            node=self.chain[self.node_id]
            node["bypass"]=not node.get("bypass",False)
            self.chain_changed()

    def delete(self):
        if self.node_id is not None:
            self.snapshot()
            self.chain.pop(self.node_id)
            self.node_id=min(self.node_id,len(self.chain)-1) if self.chain else None
            self.chain_changed()

    def undo(self):
        self.end_group()
        bank=self.history.undo(self.bank)
        if bank is not None:
            self.bank=bank
            self.node_id=None
            self.chain_changed()

    def redo(self):
        self.end_group()
        bank=self.history.redo(self.bank)
        if bank is not None:
            self.bank=bank
            self.node_id=None
            self.chain_changed()

    def choose_mic(self):
        if self.recorder is not None:
            return
        try:
            devices=capture.input_devices()
        except Exception as err:
            messagebox.showerror("Microphone",f"Microphone unavailable. Install with:\npy -3 -m pip install -r windows/requirements.txt\n\n{err}",parent=self.root)
            return
        dialog=tk.Toplevel(self.root)
        dialog.title("Input device")
        dialog.configure(bg=PANEL)
        dialog.transient(self.root)
        ttk.Label(dialog,text="Microphone",padding=14).pack(anchor="w")
        combo=ttk.Combobox(dialog,state="readonly",width=64,values=[s for _,s in devices])
        combo.current(next((i for i,(d,_) in enumerate(devices) if d==self.device),0))
        combo.pack(padx=14,pady=4)
        def select():
            self.device,self.device_name=devices[combo.current()]
            self.status_text(f"Microphone: {self.device_name}")
            dialog.destroy()
        ttk.Button(dialog,text="Use microphone",command=select).pack(padx=14,pady=14,anchor="e")
        dialog.grab_set()

    def toggle_record(self):
        if self.import_job is not None:
            return
        if self.recorder is not None:
            self.finish_record()
            return
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        try:
            self.recorder=capture.Recorder(self.device,float(self.bank.get("maxRecordingSeconds",8)))
        except Exception as err:
            messagebox.showerror("Record",f"Could not open microphone.\n{err}\n\nInstall optional audio support with:\npy -3 -m pip install -r windows/requirements.txt",parent=self.root)
            return
        self.record_started=time.monotonic()
        self.record_button.configure(text="■ Finish recording")
        self.status_text("Recording…")
        self.root.after(70,self.poll_record)

    def poll_record(self):
        if self.recorder is None:
            return
        if (self.recorder.buffer.full or not self.recorder.stream.active or
                time.monotonic()-self.record_started>self.bank.get("maxRecordingSeconds",8)+3):
            self.finish_record()
            return
        self.status_text(f"Recording    {self.recorder.buffer.seconds:.1f} s")
        self.root.after(70,self.poll_record)

    def finish_record(self):
        recorder=self.recorder
        if recorder is None:
            return
        self.recorder=None
        self.record_button.configure(text="● Record")
        try:
            recorder.close()
            # Capture to a new file first: a failed take must not destroy the previous source.
            new_path=self.capture_path.with_name("new-recording.wav")
            recorder.buffer.write(new_path)
            os.replace(new_path,self.capture_path)
            self.set_source(self.capture_path,"Microphone recording")
            if recorder.warning:
                self.status_text(f"Captured with microphone warning: {recorder.warning}")
        except Exception as err:
            self.status_text(f"Recording failed: {err}")

    def import_audio(self, play_mode=None):
        if self.recorder is not None or self.import_job is not None:
            return
        path = filedialog.askopenfilename(parent=self.root,filetypes=audio_import.FORMATS)
        if not path:
            return
        source = Path(path)
        # Unique destination: a failed import never destroys the previous take.
        self.import_count += 1
        target = Path(self.work.name) / f"import-{self.import_count}.wav"
        limit = float(self.bank.get("maxRecordingSeconds",8))
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        self.import_cancel.clear()
        self.import_button.configure(state="disabled",text="Importing…")
        self.record_button.configure(state="disabled")
        self.status_text(f"Decoding {source.name}…")
        def worker():
            try:
                result = audio_import.decode(source,target,limit,cancelled=self.import_cancel.is_set)
                self.import_queue.put((True,result))
            except Exception as err:
                self.import_queue.put((False,str(err)))
        self.import_job = threading.Thread(target=worker,daemon=True)
        self.import_job.start()
        self.root.after(50,lambda:self.poll_import(source,target,play_mode))

    def poll_import(self,source,target,play_mode):
        try:
            ok,result = self.import_queue.get_nowait()
        except queue.Empty:
            self.root.after(50,lambda:self.poll_import(source,target,play_mode))
            return
        self.import_job.join()
        self.import_job = None
        self.import_button.configure(state="normal",text="Import audio")
        self.record_button.configure(state="normal")
        if not ok:
            messagebox.showerror("Import audio",f"Could not decode {source.name}:\n{result}",parent=self.root)
            self.status_text("Import failed · Previous audio retained")
            return
        # The bank could have been changed while the decoder was working.
        current_limit = float(self.bank.get("maxRecordingSeconds",8))
        if result.seconds > current_limit + 1e-8:
            target.unlink(missing_ok=True)
            self.status_text("Bank duration changed · Import again")
            return
        if result.truncated and not messagebox.askyesno("Audio is longer than the input limit",
                f"Use the first {result.seconds:g} seconds of {source.name}? The original file is not changed.",
                parent=self.root):
            target.unlink(missing_ok=True)
            self.status_text("Import cancelled · Previous audio retained")
            return
        previous = self.source
        self.set_source(target,source.name,original=source)
        if previous is not None and previous.parent == target.parent and previous.name.startswith("import-"):
            previous.unlink(missing_ok=True)
        if play_mode:
            self.audition(play_mode)

    def set_source(self,path,label,original=None):
        self.source=path
        self.original_source=original
        self.input_view=None
        self.source_label.configure(text=label[:34])
        self.invalidate()

    def auto_changed(self):
        if self.auto.get():
            self.schedule()
        else:
            self.cancel_pending()

    def cancel_pending(self):
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending=None

    def cancel_job(self):
        self.generation+=1
        self.play_when_ready=None
        if self.job is not None:
            if self.job.poll() is None:
                self.job.kill()
            self.job.wait()
            self.job=None

    def stop_playback(self):
        if self.play_timer is not None:
            self.root.after_cancel(self.play_timer)
            self.play_timer=None
        if os.name=="nt":
            import winsound
            try:
                winsound.PlaySound(None,0)
            except RuntimeError:
                pass
        self.playing=False

    def invalidate(self):
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        self.result=None
        if self.input_view:
            self.input_view=dict(self.input_view,trim=None)
        for folder in self.render_root.iterdir():
            shutil.rmtree(folder,ignore_errors=True)
        self.refresh_info()
        self.schedule()

    def schedule(self):
        self.cancel_pending()
        if self.source and self.auto.get() and self.recorder is None and self.import_job is None:
            self.status_text("Updating preview…")
            self.pending=self.root.after(240,self.auto_render)

    def auto_render(self):
        self.pending=None
        self.start_render("wet" if self.replay.get() else None)

    def audition(self,mode):
        if self.recorder is not None or self.import_job is not None:
            return
        if not self.source:
            self.import_audio(play_mode=mode)
            return
        self.cancel_pending()
        if self.result:
            self.play(mode)
        elif self.job is not None:
            self.play_when_ready=mode
        else:
            self.start_render(mode)

    def start_render(self,play_mode):
        if not self.source or self.recorder is not None or self.import_job is not None:
            return
        self.cancel_job()
        self.stop_playback()
        self.play_when_ready=play_mode
        gen=self.generation
        folder=self.render_root/str(gen)
        folder.mkdir(exist_ok=True)
        wet,dry,metrics,log=[folder/x for x in ("wet.wav","dry.wav","metrics.json","render.log")]
        cmd=model.render_command(self.renderer,self.bank,self.button_id,self.source,wet,metrics,
                                 trim=self.trim.get(),dry=dry)
        try:
            with log.open("wb") as stream:
                self.job=subprocess.Popen(cmd,stdout=stream,stderr=subprocess.STDOUT,
                                          creationflags=model.CREATE_FLAGS)
        except OSError as err:
            self.status_text(str(err))
            return
        self.status_text("Rendering preview…")
        self.root.after(20,lambda:self.poll(gen,wet,dry,metrics,log))

    def poll(self,gen,wet,dry,metrics,log):
        if gen!=self.generation or self.job is None:
            return
        rc=self.job.poll()
        if rc is None:
            self.root.after(20,lambda:self.poll(gen,wet,dry,metrics,log))
            return
        self.job=None
        if rc:
            self.status_text(log.read_text(encoding="utf-8",errors="replace").strip()[-300:])
            return
        try:
            m=json.loads(metrics.read_text(encoding="utf-8"))
            self.result={"wet":wet,"dry":dry,"metrics":m}
            self.input_view={"duration":m["sourceSamples"]/m["sourceRate"],"envelope":m["inputEnvelope"],
                             "trim":(m["trimFirst"]/m["processingRate"],m["trimLast"]/m["processingRate"])}
            self.refresh_info()
            self.status_text("Preview ready · Tail shortened by output capacity" if m.get("tailSamples",0)<m.get("tailRequestedSamples",0) else "Preview ready · Pre-FX / Wet")
            mode=self.play_when_ready
            self.play_when_ready=None
            if mode:
                self.play(mode)
        except (OSError,ValueError,KeyError) as err:
            self.result=None
            self.status_text(f"Invalid preview output: {err}")

    def play(self,mode):
        self.stop_playback()
        if not self.result:
            return
        m=self.result["metrics"]
        n=m["drySamples"] if mode=="dry" else m["outputSamples"]
        if not n:
            self.status_text("No audio remains in this preview")
            return
        if os.name!="nt":
            self.status_text("Preview ready · Export WAV to listen on this platform")
            return
        try:
            import winsound
            winsound.PlaySound(str(self.result[mode]),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
            self.playing=True
            self.status_text("Playing pre-effect audio" if mode=="dry" else "Playing wet audio")
            self.play_timer=self.root.after(max(1,round(n/m["outputRate"]*1000)),self.play_finished)
        except (RuntimeError,OSError) as err:
            self.status_text(f"Playback failed: {err}")

    def play_finished(self):
        self.play_timer=None
        self.playing=False
        self.status_text("Preview ready")

    def space(self,event):
        if isinstance(event.widget,(ttk.Entry,tk.Entry,ttk.Combobox,ttk.Button,ttk.Checkbutton)):
            return
        if self.playing or self.job is not None:
            self.stop()
        else:
            self.audition("wet")
        return "break"

    def stop(self):
        if self.import_job is not None:
            self.import_cancel.set()
            self.status_text("Cancelling import…")
            return
        if self.recorder is not None:
            self.finish_record()
            return
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        self.status_text("Stopped")

    def export_wav(self):
        if not self.result:
            return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".wav",
                                         filetypes=[("WAV audio","*.wav")])
        if path:
            try:
                for source in (self.source,self.original_source):
                    if source and (Path(path).resolve()==source.resolve() or
                        (Path(path).exists() and source.exists() and os.path.samefile(path,source))):
                        raise OSError("Choose a different destination from the source audio")
                shutil.copyfile(self.result["wet"],path)
                self.status_text(f"Exported {Path(path).name}")
            except OSError as err:
                messagebox.showerror("Export",str(err),parent=self.root)

    def confirm_discard(self):
        return not self.dirty or messagebox.askyesno("Unsaved bank","Discard unsaved changes?",parent=self.root)

    def open_bank(self):
        if self.recorder is not None or not self.confirm_discard():
            return
        paths.BANKS.mkdir(parents=True,exist_ok=True)
        path=filedialog.askopenfilename(parent=self.root,initialdir=str(self.bank_path.parent if self.bank_path else paths.BANKS),filetypes=[("Preset bank","*.json")])
        if not path:
            return
        try:
            bank=model.read_bank(path,self.rates,self.modules)
        except (OSError,ValueError,TypeError) as err:
            messagebox.showerror("Open bank",str(err),parent=self.root)
            return
        self.bank,self.saved,self.bank_path=bank,copy.deepcopy(bank),Path(path)
        self.remember()
        self.history=model.History()
        self.end_group()
        self.button_id,self.node_id=0,None
        self.chain_changed()

    def save(self):
        if self.bank_path is None:
            return self.save_as()
        self.write_bank(self.bank_path)

    def write_bank(self,path):
        # Ctrl+S can run while a numeric field still holds keyboard focus.
        for key in list(self.parameter_controls):
            self.commit_entry(key)
        self.rename()
        try:
            model.save_bank(path,self.bank,self.rates,self.modules)
        except (OSError,ValueError) as err:
            messagebox.showerror("Save bank",str(err),parent=self.root)
            return
        self.bank_path=Path(path)
        self.saved=copy.deepcopy(self.bank)
        self.refresh_info()
        self.remember()
        self.status_text("Preset bank saved")

    def save_as(self):
        paths.BANKS.mkdir(parents=True,exist_ok=True)
        path=filedialog.asksaveasfilename(parent=self.root,initialdir=str(self.bank_path.parent if self.bank_path else paths.BANKS),defaultextension=".json",
                                          filetypes=[("Preset bank","*.json")])
        if path:
            self.write_bank(path)

    def close(self):
        if not self.confirm_discard():
            return
        self.shutdown()

    def shutdown(self):
        self.remember()
        if self.import_job is not None:
            self.import_cancel.set()
            self.import_job.join()
            self.import_job = None
        if self.recorder is not None:
            try:
                self.recorder.close()
            except Exception:
                pass
            self.recorder=None
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        self.work.cleanup()
        self.root.destroy()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renderer",default=model.find_renderer())
    parser.add_argument("--self-test", type=Path, help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.self_test:
        # Windows CI exercises the frozen runtime, including native renderer and PortAudio.
        import sounddevice as sd
        import soundfile as sf
        import numpy as np
        rates, modules = model.catalog(args.renderer,require_preview=True)
        bank = model.read_bank(model.ROOT / "docs" / "PRESET_EXAMPLE.json",rates,modules)
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"Test FLAC.flac", Path(tmp)/"Decoded.wav"
            sf.write(str(src),np.zeros(4800,dtype="float32"),48000,format="FLAC")
            imported = audio_import.decode(src,dst,1)
            assert imported.frames == 4800
            assert sf.info(str(dst)).subtype == "FLOAT"
            wet, metrics = Path(tmp)/"Wet.wav", Path(tmp)/"Metrics.json"
            subprocess.run(model.render_command(args.renderer,bank,0,dst,wet,metrics,trim=False),
                           check=True,creationflags=model.CREATE_FLAGS,timeout=20,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            assert wet.is_file() and metrics.is_file()
        args.self_test.write_text(json.dumps({"version":APP_VERSION,"effects":len(modules),
            "portaudio":sd.get_portaudio_version()[1],"libsndfile":sf.__libsndfile_version__}),encoding="utf-8")
        return
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kranium6000.SlaveBeast.Editor")
        except Exception:
            pass
    root=tk.Tk()
    root.withdraw()
    renderer=args.renderer or filedialog.askopenfilename(title="Locate slave-beast-render.exe",parent=root)
    if not renderer:
        root.destroy()
        return
    try:
        rates,modules=model.catalog(renderer,require_preview=True)
        Editor(root,renderer,rates,modules)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as err:
        messagebox.showerror("SLAVE BEAST",str(err),parent=root)
        root.destroy()
        return
    root.deiconify()
    root.mainloop()


if __name__=="__main__":
    main()
