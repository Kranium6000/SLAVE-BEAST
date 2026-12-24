"""SLAVE BEAST — offline desktop chain editor (Python 3.10+)."""
import argparse
import copy
import json
import math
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
from tkinter import ttk, filedialog, messagebox, simpledialog

import capture
import audio_import
import model
import ui_logic
import esp_budget
import modulation
import paths
import updater
from version import APP_VERSION

# Shared neutral surfaces, bone-white type and a single restrained brand accent.
BG = "#101012"
PANEL = "#19191c"
SURFACE = "#25252a"
BORDER = "#34343a"
FG = "#f0eee9"
DIM = "#b0afb6"
ACCENT = "#a73953"
WET = "#f09aad"
DRY = "#8bbdeb"
WARN = "#efbd70"
OVER = "#f091b5"
SELECTED = "#373039"
FOCUS = "#cbb3c0"
MOTION_MS = 140

def system_motion_enabled():
    """Respect Windows' accessibility animation preference; no OS dependency."""
    if os.name!="nt":return True
    try:
        import ctypes
        enabled=ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(enabled),0):
            return bool(enabled.value)
    except (AttributeError,OSError):
        pass
    return True
TRANSPORT_TAG = "SlaveBeastTransport"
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
         "paulStretch":"Paulstretch","spectralFreeze":"Spectral Freeze","spectralSmear":"Spectral Smear","formantShift":"Formant Shift","wsola":"WSOLA Time/Pitch","vocoder":"Vocoder","phaseVocoder":"Phase Vocoder","eventShuffle":"Event Shuffle","eventRepeat":"Event Repeat","eventStutter":"Event Stutter","eventReverse":"Event Reverse"}
LABELS = {"carrierHz":"Carrier frequency","carrier":"Carrier waveform","bands":"Bands","spreadCents":"Detune","formantSt":"Formant shift","bandwidth":"Bandwidth","unvoiced":"Unvoiced noise","freeze":"Envelope freeze","reverseBands":"Reverse bands","frequencyHz":"Frequency", "gainDb":"Gain", "q":"Q", "delayMs":"Delay",
          "ratio":"Ratio", "start":"Start", "end":"End", "drive":"Drive", "feedback":"Feedback",
          "wetMix":"Mix","makeupDb":"Makeup gain",
          "coefficient":"Coefficient", "mix":"Internal mix", "peak":"Peak", "gain":"Gain", "passes":"Passes", "decay":"Decay per pass",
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
        super().__init__(parent, height=124, bg=PANEL, highlightthickness=0)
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


class Slider(tk.Canvas):
    """Compact direct-position slider; actual range mapping is owned by model."""
    def __init__(self,parent,variable,command,*,disabled=False):
        super().__init__(parent,height=22,bg=PANEL,highlightthickness=0,
                         takefocus=not disabled,cursor="arrow")
        self.variable,self.command,self.disabled=variable,command,disabled
        self.trace=variable.trace_add("write",self.redraw)
        self.bind("<Configure>",self.redraw)
        self.bind("<FocusIn>",self.redraw)
        self.bind("<FocusOut>",self.redraw)
        self.bind("<Button-1>",self.press)
        self.bind("<B1-Motion>",self.press)
        self.bind("<Left>",lambda e:self.nudge(-.01))
        self.bind("<Right>",lambda e:self.nudge(.01))
        self.bind("<Home>",lambda e:self.change(0))
        self.bind("<End>",lambda e:self.change(1))
        self.bind("<Destroy>",self.dispose)
    def dispose(self,event):
        if event.widget is self:
            try:self.variable.trace_remove("write",self.trace)
            except tk.TclError:pass
    def redraw(self,*_):
        if not self.winfo_exists():return
        self.delete("all")
        left,right=8,max(9,self.winfo_width()-8)
        x=left+(right-left)*max(0,min(1,self.variable.get()))
        color="#59606a" if self.disabled else WET
        self.create_line(left,11,right,11,fill=BORDER,width=4,capstyle="round")
        self.create_line(left,11,x,11,fill=color,width=4,capstyle="round")
        self.create_oval(x-5,6,x+5,16,fill=color,outline="")
        if self.focus_get()==self and not self.disabled:
            self.create_oval(x-8,3,x+8,19,outline=DIM)
    def change(self,value):
        if not self.disabled:
            self.command(max(0,min(1,value)))
        return "break"
    def press(self,event):
        if not self.disabled:
            self.focus_set()
            return self.change((event.x-8)/max(1,self.winfo_width()-16))
        return "break"
    def nudge(self,value):
        return self.change(self.variable.get()+value)


class BudgetMeter(tk.Canvas):
    """Text carries the exact state; the bar only visualizes its fraction."""
    def __init__(self,parent):
        super().__init__(parent,height=8,bg=PANEL,highlightthickness=0)
        self.value=0.0
        self.target=0.0
        self.color=DRY
        self.motion=system_motion_enabled()
        self.job=None
        self.bind("<Configure>",lambda _:self.draw())
        self.bind("<Destroy>",self.dispose)
    def dispose(self,event):
        if event.widget is self and self.job is not None:
            self.after_cancel(self.job)
            self.job=None
    def draw(self):
        self.delete("all")
        w=max(1,self.winfo_width())
        self.create_rectangle(0,1,w,7,fill=BORDER,outline="")
        if self.value>0:
            self.create_rectangle(0,1,w*self.value,7,fill=self.color,outline="")
    def show(self,value,color,animate=True):
        target=max(0.0,min(1.0,value))
        if self.target==target and self.color==color:return
        if self.job is not None:
            self.after_cancel(self.job)
            self.job=None
        self.target,self.color=target,color
        if not animate or not self.motion or target==0 or not self.winfo_ismapped():
            self.value=target
            self.draw()
            return
        start=self.value
        began=time.monotonic()
        def step():
            t=min(1,(time.monotonic()-began)*1000/MOTION_MS)
            self.value=start+(target-start)*(1-(1-t)**3)
            self.draw()
            self.job=self.after(16,step) if t<1 else None
        step()


class ScrollPanel(ttk.Frame):
    """Inspector scrolling stays local, including when hovering its child widgets."""
    def __init__(self,parent):
        super().__init__(parent,style="Panel.TFrame")
        self.canvas=tk.Canvas(self,bg=PANEL,highlightthickness=0,width=1,height=1)
        self.bar=ttk.Scrollbar(self,orient="vertical",command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left",fill="both",expand=True)
        self.bar.pack(side="right",fill="y")
        self.content=ttk.Frame(self.canvas,style="Panel.TFrame",padding=(0,0,9,0))
        self.slot=self.canvas.create_window((0,0),window=self.content,anchor="nw")
        self.content.bind("<Configure>",self.sync)
        self.canvas.bind("<Configure>",self.resize)
        self.canvas.bind("<MouseWheel>",self.wheel)
    def sync(self,_=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
    def resize(self,event):
        self.canvas.itemconfigure(self.slot,width=event.width)
        self.sync()
    def wheel(self,event):
        self.canvas.yview_scroll(-max(-4,min(4,int(event.delta/120) or (1 if event.delta>0 else -1))),"units")
        return "break"
    def wire(self,widget):
        widget.bind("<MouseWheel>",self.wheel,add="+")
        for child in widget.winfo_children():self.wire(child)


class LevelDialog(simpledialog.Dialog):
    def __init__(self,parent,button):
        self.button=button
        self.values=None
        super().__init__(parent,title="Level targets")
    def body(self,master):
        master.configure(bg=BG)
        self.fields={}
        for i,(key,label) in enumerate((("inputRmsDb","Input · after trim"),("outputRmsDb","Output · after FX"))):
            value=self.button.get(key)
            enabled=tk.BooleanVar(value=value is not None)
            target=tk.StringVar(value=str(value if value is not None else -24))
            ttk.Checkbutton(master,text=label,variable=enabled).grid(row=i,column=0,sticky="w",padx=8,pady=8)
            box=ttk.Entry(master,textvariable=target,width=8)
            box.grid(row=i,column=1,padx=6)
            ttk.Label(master,text="dBFS RMS").grid(row=i,column=2,padx=8)
            self.fields[key]=(enabled,target)
        ttk.Label(master,text="Gated RMS · max boost +18 dB · peak-limited.\nTargets may not be reached with very quiet or transient audio.",
                  foreground=DIM,justify="left").grid(row=2,column=0,columnspan=3,padx=8,pady=8,sticky="w")
        return master
    def validate(self):
        try:
            self.values={key:model.number(float(target.get()),-40,-10,key) if enabled.get() else None
                         for key,(enabled,target) in self.fields.items()}
            return True
        except ValueError:
            messagebox.showwarning("Level targets","Enter targets between -40 and -10 dBFS.",parent=self)
            return False
    def apply(self):
        self.result=self.values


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
        self.source_seconds = None
        self.last_mode = "wet"
        self.space_down = False
        self.space_release_job = None
        self.full_range = tk.BooleanVar(value=bool(self.settings.get("fullRange",False)))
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
        self.budget_prediction = None
        self.drag_origin = None
        self.chain_menu = None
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
        r.geometry("1260x820")
        r.minsize(960, 660)
        r.configure(bg=BG)
        # Allocate fixed header/dock/footer before the flexible editor area.
        # Pack order used to hide late-packed controls on small windows.
        r.columnconfigure(0,weight=1)
        r.rowconfigure(1,weight=1)
        style = ttk.Style(r)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, fieldbackground=SURFACE,
                        bordercolor=BORDER, troughcolor=BG, font=(FONT,10))
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("Title.TLabel",background=PANEL,font=(FONT,12,"bold"))
        style.configure("Meta.TLabel",background=PANEL,foreground=DIM,font=(FONT,9))
        style.configure("BudgetValue.TLabel",background=PANEL,font=(FONT,11,"bold"))
        style.configure("Link.TButton",background=PANEL,foreground=DIM,padding=(4,2),
                        font=(FONT,9),borderwidth=0,relief="flat")
        style.map("Link.TButton",background=[("active",SURFACE),("disabled",PANEL)],
                  foreground=[("disabled","#717078"),("active",FG)])
        style.configure("Section.TLabel",background=PANEL,foreground=DIM,font=(FONT,10,"bold"))
        style.configure("Small.TButton",padding=(7,3),font=(FONT,9))
        style.configure("Text.TButton",background=PANEL,foreground=FG,padding=(4,4),
                        anchor="w",font=(FONT,10))
        style.configure("Warn.TLabel",background=PANEL,foreground=WARN,font=(FONT,9))
        style.configure("TScrollbar",background=BORDER,troughcolor=PANEL,bordercolor=PANEL,
                        arrowcolor=DIM,lightcolor=BORDER,darkcolor=BORDER,arrowsize=10,
                        relief="flat",borderwidth=0)
        style.map("TScrollbar",background=[("active","#5b5861")])
        style.configure("Dim.TLabel", background=PANEL, foreground=DIM)
        style.configure("TButton", background=SURFACE, padding=(10,6), relief="flat", borderwidth=0)
        style.map("TButton", background=[("disabled",PANEL),("pressed","#40323a"),("active","#36343b")],
                  foreground=[("disabled","#77757d")],bordercolor=[("focus",FOCUS)])
        style.configure("Accent.TButton", background=ACCENT, foreground="white")
        style.map("Accent.TButton", background=[("disabled",PANEL),("pressed","#862b41"),("active","#bd4b66")])
        style.configure("TCheckbutton", background=PANEL, padding=4)
        style.configure("TCombobox", selectbackground=SURFACE, selectforeground=FG)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
        style.configure("TEntry",insertcolor=FG,padding=(7,4),relief="flat",
                        lightcolor=SURFACE,darkcolor=SURFACE)
        style.map("TEntry",bordercolor=[("focus",FOCUS)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        rowheight=32,borderwidth=0,relief="flat",lightcolor=PANEL,darkcolor=PANEL)
        style.map("Treeview",background=[("selected",SELECTED)],
                  foreground=[("selected",FG)],bordercolor=[("focus",FOCUS)])
        style.configure("Treeview.Heading", background=SURFACE, foreground=DIM, relief="flat")
        style.configure("Horizontal.TScale", background=PANEL, troughcolor=SURFACE, sliderlength=18)
        r.option_add("*TCombobox*Listbox.background", SURFACE)
        r.option_add("*TCombobox*Listbox.foreground", FG)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

        top = ttk.Frame(r, padding=(18,12))
        top.grid(row=0,column=0,sticky="ew")
        ttk.Label(top,text="SLAVE BEAST",font=(FONT,15,"bold")).pack(side="left")
        ttk.Frame(top,width=1,height=20).pack(side="left",padx=(14,0))
        self.file_label = ttk.Label(top,foreground=DIM,width=1)
        for label, fn in (("Save As", self.save_as), ("Save", self.save), ("Open", self.open_bank)):
            ttk.Button(top, text=label, command=fn).pack(side="right", padx=3)
        self.redo_button = ttk.Button(top, text="Redo", command=self.redo)
        self.redo_button.pack(side="right", padx=3)
        self.undo_button = ttk.Button(top, text="Undo", command=self.undo)
        self.undo_button.pack(side="right", padx=3)
        self.file_label.pack(side="left",padx=(12,8),fill="x",expand=True)

        body = ttk.Frame(r)
        body.grid(row=1,column=0,sticky="nsew",padx=16,pady=(0,8))
        body.columnconfigure(0,minsize=172,weight=0)
        body.columnconfigure(1,minsize=300,weight=2)
        body.columnconfigure(2,minsize=330,weight=3)
        body.rowconfigure(0, weight=1)
        left, mid, right = [ttk.Frame(body, style="Panel.TFrame", padding=12) for _ in range(3)]
        for col, frame in enumerate((left,mid,right)):
            frame.grid(row=0,column=col,sticky="nsew",padx=(0,9) if col<2 else 0)

        # Compact fixed settings first, flexible preset list takes remaining height.
        self.heading(left,"Presets")
        preset_settings=ttk.Frame(left,style="Panel.TFrame")
        preset_settings.pack(side="bottom",fill="x")
        ttk.Separator(preset_settings).pack(fill="x",pady=(0,8))
        ttk.Label(preset_settings,text="Processing rate",style="Meta.TLabel").pack(anchor="w",pady=(0,3))
        self.rate=ttk.Combobox(preset_settings,values=[f"{n/1000:g} kHz" for n in self.rates],
                               state="readonly",width=13)
        self.rate.pack(fill="x")
        self.rate.bind("<<ComboboxSelected>>",self.change_rate)
        self.trim=tk.BooleanVar(value=True)
        self.trim_toggle=ttk.Checkbutton(preset_settings,text="Auto-trim silence",variable=self.trim,
                                          command=self.invalidate)
        self.trim_toggle.pack(anchor="w",pady=(5,0))
        self.level_button=ttk.Button(preset_settings,text="Level targets…",style="Small.TButton",command=self.edit_levels)
        self.level_button.pack(fill="x",pady=(4,0))
        rename=ttk.Button(left,text="Rename…",style="Link.TButton",command=self.rename_dialog)
        rename.pack(side="bottom",anchor="w",pady=(0,7))
        self.buttons = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground=SELECTED,
                                  selectforeground="white", borderwidth=0, highlightthickness=0,
                                  activestyle="none", font=(FONT,11), exportselection=False,
                                  height=6,width=17,selectborderwidth=0)
        self.buttons.pack(fill="both",expand=True,pady=(0,5))
        self.buttons.bind("<<ListboxSelect>>", self.select_button)

        head = ttk.Frame(mid, style="Panel.TFrame")
        head.pack(fill="x", pady=(0,10))
        ttk.Label(head,text="Effect chain",font=(FONT,13,"bold"),style="Panel.TLabel").pack(side="left")
        self.chain_count = ttk.Label(head,style="Dim.TLabel")
        self.chain_count.pack(side="right")
        self.add_button=ttk.Button(head,text="+ Add",style="Accent.TButton",command=self.add_menu)
        self.add_button.pack(side="right",padx=(0,10))
        # Pack fixed footer before the chain viewport to avoid clipping in small windows.
        bar=ttk.Frame(mid,style="Panel.TFrame")
        bar.pack(side="bottom",fill="x",pady=(6,0))
        ttk.Label(bar,text="Drag to reorder · Right-click for actions",style="Meta.TLabel").pack(side="left")
        ttk.Button(bar,text="⋯",style="Link.TButton",command=self.more_menu).pack(side="right")
        budget=ttk.Frame(mid,style="Panel.TFrame")
        budget.pack(side="bottom",fill="x",pady=(8,0))
        ttk.Separator(budget).pack(fill="x",pady=(0,8))
        budget_head=ttk.Frame(budget,style="Panel.TFrame")
        budget_head.pack(fill="x")
        ttk.Label(budget_head,text="ESP render budget",style="Section.TLabel").pack(side="left")
        self.budget_details=ttk.Button(budget_head,text="Details",style="Link.TButton",
                                      command=self.show_budget_details,state="disabled")
        self.budget_details.pack(side="right")
        budget_info=ttk.Frame(budget,style="Panel.TFrame")
        budget_info.pack(fill="x",pady=(3,4))
        self.timing=ttk.Label(budget_info,style="BudgetValue.TLabel")
        self.timing.pack(side="left")
        self.budget_state=ttk.Label(budget_info,style="Meta.TLabel")
        self.budget_state.pack(side="right")
        self.budget_bar=BudgetMeter(budget)
        self.budget_bar.pack(fill="x",pady=(0,4))
        self.budget_note=ttk.Label(budget,style="Meta.TLabel")
        self.budget_note.pack(anchor="w")
        stack=ttk.Frame(mid,style="Panel.TFrame")
        stack.pack(fill="both",expand=True)
        self.tree = ttk.Treeview(stack,columns=("state","effect","time"),show="headings",selectmode="browse")
        self.tree.heading("state",text="On")
        self.tree.heading("effect",text="Effect")
        self.tree.heading("time",text="PC ms")
        self.tree.column("state",width=40,minwidth=38,stretch=False,anchor="center")
        self.tree.column("effect",width=180,minwidth=100)
        self.tree.column("time",width=65,minwidth=55,stretch=False,anchor="e")
        self.tree.tag_configure("bypassed",foreground="#92909b")
        self.tree.tag_configure("alternate",background="#1d1d21")
        self.tree.pack(side="left",fill="both",expand=True)
        self.drop_line=tk.Frame(self.tree,bg=WET,height=2)
        scroll = ttk.Scrollbar(stack,orient="vertical",command=self.tree.yview)
        scroll.pack(side="right",fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>",self.select_node)
        self.tree.bind("<ButtonPress-1>",self.drag_start)
        self.tree.bind("<B1-Motion>",self.drag_motion)
        self.tree.bind("<ButtonRelease-1>",self.drag_end)
        self.tree.bind("<Button-3>",self.context_menu)
        self.tree.bind("<Shift-F10>",self.keyboard_menu)
        self.tree.bind("<Insert>",lambda _:self.add_menu())
        self.tree.bind("<Delete>",lambda _:self.delete())
        self.tree.bind("<Control-Up>",lambda _:self.move(-1))
        self.tree.bind("<Control-Down>",lambda _:self.move(1))
        inspector_head=ttk.Frame(right,style="Panel.TFrame")
        inspector_head.pack(fill="x",pady=(0,10))
        ttk.Label(inspector_head,text="Parameters",style="Title.TLabel").pack(side="left")
        ttk.Checkbutton(inspector_head,text="Full range",variable=self.full_range,
                        command=self.toggle_range).pack(side="right")
        self.inspector_scroll = ScrollPanel(right)
        self.inspector_scroll.pack(fill="both",expand=True)
        self.inspector=self.inspector_scroll.content
        dock = ttk.Frame(r,style="Panel.TFrame",padding=(12,8))
        dock.grid(row=2,column=0,sticky="ew",padx=16,pady=(0,4))
        controls = ttk.Frame(dock,style="Panel.TFrame")
        controls.pack(fill="x",pady=(0,7))
        self.record_button = ttk.Button(controls,text="● Record",style="TButton",command=self.toggle_record)
        self.record_button.pack(side="left",padx=(0,4))
        ttk.Button(controls,text="Mic…",command=self.choose_mic).pack(side="left",padx=(0,8))
        self.import_button = ttk.Button(controls,text="Import audio",command=self.import_audio)
        self.import_button.pack(side="left",padx=(0,8))
        self.source_label = ttk.Label(controls,text="No input",style="Dim.TLabel",width=1)
        self.source_label.pack(side="left",fill="x",expand=True)
        self.dry_button = ttk.Button(controls,text="▶ Pre-FX",command=lambda:self.audition("dry"))
        self.dry_button.pack(side="left",padx=3)
        self.wet_button = ttk.Button(controls,text="▶ Wet",style="Accent.TButton",command=lambda:self.audition("wet"))
        self.wet_button.pack(side="left",padx=3)
        self.stop_button=ttk.Button(controls,text="■ Stop",command=self.stop)
        self.stop_button.pack(side="left",padx=3)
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
        ttk.Label(options,text="Space  Play / Stop",style="Dim.TLabel",font=(FONT,9)).pack(side="right")
        footer = ttk.Frame(r,padding=(16,2,16,7))
        footer.grid(row=3,column=0,sticky="ew")
        footer.columnconfigure(0,weight=1)
        self.status=ttk.Label(footer,text="Offline · ESP not connected",foreground=DIM,width=1)
        self.status.grid(row=0,column=0,sticky="ew")
        ttk.Label(footer,text=f"v{APP_VERSION}",foreground=DIM).grid(row=0,column=2,padx=(8,0))
        self.update_button=ttk.Button(footer,text="Check for updates",style="Small.TButton",command=self.update_clicked)
        self.update_button.grid(row=0,column=1)
        r.bind("<Control-s>",lambda _: self.save())
        r.bind("<Control-Shift-S>",lambda _: self.save_as())
        r.bind("<Control-z>",lambda _: self.undo())
        r.bind("<Control-y>",lambda _: self.redo())
        r.bind_class(TRANSPORT_TAG,"<KeyPress-space>",self.space)
        r.bind_class(TRANSPORT_TAG,"<KeyRelease-space>",self.release_space)
        r.bind("<FocusOut>",lambda _:r.after_idle(self.check_focus),add="+")
        self.wire_transport(r)

    def wire_transport(self,widget):
        # A first-priority bind tag prevents focused buttons, sliders, entries
        # and tree widgets from consuming Space before transport sees it.
        tags=widget.bindtags()
        if TRANSPORT_TAG not in tags:
            widget.bindtags((TRANSPORT_TAG,*tags))
        for child in widget.winfo_children():
            self.wire_transport(child)

    def remember(self):
        try:
            self.settings["lastBank"] = str(self.bank_path.resolve()) if self.bank_path else None
            self.settings["fullRange"] = self.full_range.get()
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
        busy=text.startswith(("Rendering","Updating preview","Decoding","Recording","Cancelling"))
        self.status.configure(foreground=DRY if busy else FG if text.startswith(("Preview ready","Playing")) else DIM)

    def refresh(self):
        self.refreshing = True
        self.buttons.delete(0,"end")
        for b in self.bank["buttons"]:
            self.buttons.insert("end",f"  {b['id']+1:02d}   {b['name']}")
        self.buttons.selection_set(self.button_id)
        self.rate.current(self.rates.index(self.button["processingSampleRate"]))
        self.tree.delete(*self.tree.get_children())
        for i,node in enumerate(self.chain):
            self.tree.insert("","end",iid=str(i),values=("○" if node.get("bypass") else "●",
                f"{i+1:02d}   {title(node['type'])}"+("  ~" if node.get("modulation") else ""),"—"),tags=tuple(t for t,enabled in (("alternate",i%2),("bypassed",node.get("bypass"))) if enabled))
        if self.node_id is not None and 0 <= self.node_id < len(self.chain):
            self.tree.selection_set(str(self.node_id))
            self.tree.see(str(self.node_id))
        else:
            self.node_id = None
        self.refreshing = False
        self.show_inspector()
        self.refresh_info()

    def edit_levels(self):
        dialog=LevelDialog(self.root,self.button)
        if dialog.result is None:return
        if all(self.button.get(k)==v for k,v in dialog.result.items()):return
        self.snapshot()
        for k,v in dialog.result.items():
            if v is None:self.button.pop(k,None)
            else:self.button[k]=v
        self.invalidate()
        self.refresh()

    def refresh_info(self,redraw=True):
        enabled=sum(self.button.get(k) is not None for k in ("inputRmsDb","outputRmsDb"))
        self.level_button.configure(text=f"Level targets ({enabled})…" if enabled else "Level targets…")
        self.file_label.configure(text=(self.bank_path.name if self.bank_path else "Untitled bank") +
                                  ("  •" if self.dirty else ""))
        self.undo_button.configure(state="normal" if self.history.past else "disabled")
        self.redo_button.configure(state="normal" if self.history.future else "disabled")
        self.chain_count.configure(text=f"{len(self.chain)} FX")
        self.add_button.configure(state="normal" if len(self.chain)<model.MAX_NODES else "disabled")
        metrics = self.result["metrics"] if self.result else None
        times = {n["index"]:n["elapsedMs"] for n in metrics["nodes"]} if metrics else {}
        for i in range(len(self.chain)):
            if self.tree.exists(str(i)):
                self.tree.set(str(i),"time",f"{times[i]:.2f}" if i in times else "—")
        target=self.bank.get("latencyBudgetMs",1000)
        self.budget_prediction=None
        self.budget_details.configure(state="disabled")
        text=f"— / {target:g} ms"
        state="Awaiting preview"
        note="Estimate · ESP not measured"
        color=DIM
        fraction=0
        if metrics:
            prediction=esp_budget.for_preview(metrics,trim=self.trim.get())
            self.budget_prediction=prediction
            middle=prediction["scenarios"]["middle"]["ms"]
            fraction=middle/target
            percent=round(fraction*100)
            text=f"{middle:.0f} / {target:g} ms"
            state=f"{percent}% · "+("Over" if fraction>1 else "Near limit" if fraction>=.8 else "Within")
            color=OVER if fraction>1 else WARN if fraction>=.8 else DRY
            note="Estimate · Uncalibrated"
            self.budget_details.configure(state="normal")
        self.timing.configure(text=text,foreground=FG)
        self.budget_state.configure(text=state,foreground=color)
        self.budget_note.configure(text=note)
        self.budget_bar.show(fraction,color)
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
        if redraw:self.waves.draw()
        self.export.configure(state="normal" if self.result else "disabled")

    def show_budget_details(self):
        if not self.budget_prediction or not self.result:return
        prediction=self.budget_prediction
        metrics=self.result["metrics"]
        middle=prediction["scenarios"]["middle"]
        stages=middle["stageMs"]
        # The existing model includes conversion and resampling, not just effects.
        grouped=[
            ("Effects",sum(v for k,v in stages.items() if k.startswith("node:"))),
            ("Rate conversion / copy",sum(stages.get(k,0) for k in ("inputSrc","outputSrc","srcKernel"))),
            ("PCM I/O + trim + preparation",sum(stages.get(k,0) for k in ("pcmIn","pcmOut","trim","dspSetupAndTail"))),
            ("Level targets",stages.get("levelTargets",0)),
        ]
        rows="\n".join(f"{name}:  {ms:.0f} ms" for name,ms in grouped)
        memory=prediction["bufferBytesTotal"]/2**20
        tail=metrics.get("tailSamples",0)/metrics["processingRate"]
        levels="".join(f"{label} RMS gain: {20*math.log10(max(metrics.get(key,1),1e-12)):+.1f} dB\n"
                       for label,key,enabled in (("Input","inputRmsGain","inputRmsEnabled"),("Output","outputRmsGain","outputRmsEnabled"))
                       if metrics.get(enabled))
        messagebox.showinfo("ESP budget breakdown",
            f"Estimated total: {middle['ms']:.0f} ms\n\n{rows}\n\n{levels}"
            f"PC DSP: {metrics['timingMs']['dsp']:.1f} ms\n"
            f"PC total: {metrics['timingMs']['total']:.1f} ms\n"
            f"Modeled buffers: {memory:.1f} MiB\nOutput tail: {tail:.2f} s\n\n"
            "Uncalibrated model, not a measured ESP benchmark or peak device RAM.",
            parent=self.root)

    def guide_seconds(self):
        return self.source_seconds if self.source_seconds is not None else self.bank.get("maxRecordingSeconds",8)

    def toggle_range(self):
        self.end_group()
        self.show_inspector()
        self.remember()

    def position(self,key,value):
        g=self.parameter_guides[key]
        p,_,_,_,_,log=self.parameter_controls[key]
        return model.slider_position(value,g.low,g.high,log)

    def range_text(self,key,value):
        g=self.parameter_guides[key]
        if g.reason=="Chain exceeds output capacity":
            return g.reason
        if not g.restricted:
            return ""
        prefix="Outside guide · " if not g.low<=value<=g.high else "Guide "
        return f"{prefix}{fmt(g.low)}–{fmt(g.high)}"

    def update_range_label(self,key,value):
        g=self.parameter_guides[key]
        label=self.parameter_limits.get(key)
        if label:
            label.configure(text=self.range_text(key,value),
                style="Warn.TLabel" if g.reason=="Chain exceeds output capacity" or not g.low<=value<=g.high else "Dim.TLabel")

    def show_inspector(self):
        previous=self.refreshing
        self.refreshing=True
        self.parameter_controls={}
        self.parameter_limits={}
        self.parameter_guides={}
        self.slider_widgets={}
        self.fft_info=None
        for widget in self.inspector.winfo_children():widget.destroy()
        self.inspector_scroll.canvas.yview_moveto(0)
        if self.node_id is None:
            ttk.Label(self.inspector,text="Select an effect",style="Dim.TLabel").pack(anchor="w",pady=8)
            self.refreshing=previous
            self.wire_transport(self.inspector)
            return
        node=self.chain[self.node_id]
        module=self.modules[node["type"]]
        ttk.Label(self.inspector,text=title(node["type"]),font=(FONT,18,"bold"),style="Panel.TLabel").pack(anchor="w")
        ttk.Label(self.inspector,text=ui_logic.CATEGORY_NAMES.get(module["category"],module["category"].title())+
                  ("  ·  Bypassed" if node.get("bypass") else ""),style="Dim.TLabel").pack(anchor="w",pady=(1,10))
        for p in sorted(module["parameters"],key=lambda p:p["id"]!="wetMix"):
            key=p["id"]
            g=ui_logic.guided_range(p,self.bank,self.button_id,self.node_id,self.guide_seconds(),
                                    full=self.full_range.get())
            lo,hi=g.hard_low,g.hard_high
            # Frequencies, long times and gain/drive benefit from perceptual spacing.
            log=(not p.get("integer") and lo>=0 and
                 ((p["unit"] in ("Hz","ms","s") and hi/max(lo,1)>8) or
                  (lo>0 and key in ("drive","q","ratio","pitchRatio") and hi/lo>=4)))
            frame=ttk.Frame(self.inspector,style="Panel.TFrame")
            frame.pack(fill="x",pady=(0,9))
            row=ttk.Frame(frame,style="Panel.TFrame")
            row.pack(fill="x")
            ttk.Label(row,text=LABELS.get(key,key),style="Panel.TLabel").pack(side="left")
            enabled=key in node.get("modulation",{})
            value=tk.StringVar(value=fmt(node[key]))
            entry=ttk.Entry(row,textvariable=value,width=9,justify="right")
            entry.pack(side="right")
            entry.bind("<Return>",lambda _,k=key,v=value:self.commit_entry(k,v))
            entry.bind("<FocusOut>",lambda _,k=key,v=value:self.commit_entry(k,v))
            unit=p["unit"] if p["unit"]!="ratio" else ""
            if unit:ttk.Label(row,text=unit,style="Dim.TLabel",font=(FONT,9)).pack(side="right",padx=(0,5))
            pos=tk.DoubleVar(value=model.slider_position(node[key],g.low,g.high,log))
            self.parameter_controls[key]=(p,value,pos,lo,hi,log)
            self.parameter_guides[key]=g
            slider=Slider(frame,pos,lambda x,k=key:self.slide(k,x),disabled=enabled or g.low==g.high)
            slider.pack(fill="x",pady=(1,0))
            self.slider_widgets[key]=slider
            slider.bind("<ButtonPress-1>",lambda _:self.end_group(),add="+")
            slider.bind("<ButtonRelease-1>",lambda _:self.end_group(),add="+")
            actions=ttk.Frame(frame,style="Panel.TFrame")
            actions.pack(fill="x")
            label=ttk.Label(actions,style="Dim.TLabel",font=(FONT,9))
            label.pack(side="left")
            self.parameter_limits[key]=label
            self.update_range_label(key,node[key])
            reset=ttk.Button(actions,text="Reset",style="Link.TButton",command=lambda k=key:self.reset_param(k))
            reset.pack(side="right",padx=(4,0))
            if p.get("modulatable"):
                ttk.Button(actions,text="Mod ✓" if enabled else "Mod…",style="Link.TButton",
                           command=lambda k=key:self.edit_mod(k)).pack(side="right")
                if enabled:
                    entry.configure(state="disabled")
                    reset.configure(state="disabled")
                    ttk.Label(frame,text=f"Automated · {node['modulation'][key]['source']}",style="Dim.TLabel",font=(FONT,9)).pack(anchor="w")
            if key=="wetMix" and module["changesLength"]:
                ttk.Label(frame,text="Parallel blend · retains longer branch",style="Meta.TLabel").pack(anchor="w")
            if node["type"]=="vocoder" and key=="carrier":
                ttk.Label(frame,text="0 Saw · 1 Square · 2 Pulse · 3 Noise",style="Dim.TLabel").pack(anchor="w")
            if key=="seed":
                ttk.Button(actions,text="Reroll",style="Small.TButton",command=self.reroll_seed).pack(side="right")
        if module["category"]=="spectral" or node["type"]=="wsola":
            self.fft_info=ttk.Label(self.inspector,style="Dim.TLabel",wraplength=275)
            self.fft_info.pack(anchor="w",pady=(4,0))
            self.update_fft_info()
        self.refreshing=previous
        self.inspector_scroll.wire(self.inspector)
        self.inspector_scroll.sync()
        self.wire_transport(self.inspector)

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
            pos.set(self.position(key,node[key]))
            return False
        if value != node[key]:
            self.snapshot(group)
            node[key]=value
            if node["type"]=="slice" and key=="divisions":
                node["index"]=min(node["index"],value)
                ip,iv,ipos,ilo,_,ilog=self.parameter_controls["index"]
                _,ihi=model.bounds(ip,self.button["processingSampleRate"],node)
                self.parameter_controls["index"]=(ip,iv,ipos,ilo,ihi,ilog)
                self.parameter_guides["index"]=ui_logic.Range(ilo,ihi,ilo,ihi)
                self.update_range_label("index",node["index"])
                iv.set(fmt(node["index"]))
                ipos.set(self.position("index",node["index"]))
                slider=self.slider_widgets["index"]
                slider.disabled=ilo==ihi
                slider.configure(takefocus=not slider.disabled)
                slider.redraw()
            self.invalidate(light=True)
            if key in ("windowMs","grainMs"):self.update_fft_info()
        var.set(fmt(node[key]))
        pos.set(self.position(key,node[key]))
        self.update_range_label(key,node[key])
        return True

    def slide(self,key,position):
        if self.refreshing or key not in self.parameter_controls or self.node_id is None:
            return
        p,_,_,lo,hi,log = self.parameter_controls[key]
        g=self.parameter_guides[key]
        value = model.slider_value(position,g.low,g.high,log)
        if key=="windowMs":
            rate=self.button["processingSampleRate"]
            value=1000*model.fft_window_samples(value,rate)/rate
        value = round(value) if p.get("integer") else float(fmt(value))
        value = max(g.low,min(g.high,value))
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

    def rename_dialog(self):
        name=simpledialog.askstring("Rename preset","Name",initialvalue=self.button["name"],parent=self.root)
        if name and name.strip() and name.strip()!=self.button["name"]:
            self.snapshot()
            self.button["name"]=name.strip()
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

    def menu(self,parent):
        return tk.Menu(parent,tearoff=False,bg=SURFACE,fg=FG,activebackground=ACCENT,
                       activeforeground="white",font=(FONT,10),borderwidth=1)

    def make_chain_menu(self,insert_at,selected=None):
        if self.chain_menu:
            self.chain_menu.destroy()
        menu=self.menu(self.root)
        self.chain_menu=menu
        # The categories themselves are the first level, not hidden under Add.
        for category,kinds in ui_logic.effect_groups(self.modules,title):
            sub=self.menu(menu)
            for kind in kinds:
                sub.add_command(label=title(kind),command=lambda k=kind,i=insert_at:self.add(k,i))
            menu.add_cascade(label=category,menu=sub,state="normal" if len(self.chain)<model.MAX_NODES else "disabled")
        if selected is not None:
            node=self.chain[selected]
            menu.add_separator()
            menu.add_command(label="Enable" if node.get("bypass") else "Bypass",command=self.bypass)
            menu.add_command(label="Duplicate",command=self.duplicate,
                             state="normal" if len(self.chain)<model.MAX_NODES else "disabled")
            menu.add_command(label="Move up",command=lambda:self.move(-1),state="normal" if selected>0 else "disabled")
            menu.add_command(label="Move down",command=lambda:self.move(1),state="normal" if selected<len(self.chain)-1 else "disabled")
            menu.add_separator()
            menu.add_command(label="Delete",command=self.delete,accelerator="Del")
        return menu

    def post_chain_menu(self,x,y,selected=None):
        # Right-clicked row is explicit: insert after that row; blank = append.
        if selected is not None:
            self.tree.selection_set(str(selected))
            self.tree.focus(str(selected))
            self.select_node()
        elif self.tree.selection():
            self.tree.selection_remove(*self.tree.selection())
            self.select_node()
        self.tree.focus_set()
        menu=self.make_chain_menu(selected+1 if selected is not None else len(self.chain),selected)
        try:
            menu.tk_popup(x,y)
        finally:
            menu.grab_release()
        return "break"

    def context_menu(self,event):
        row=self.tree.identify_row(event.y)
        return self.post_chain_menu(event.x_root,event.y_root,int(row) if row else None)

    def keyboard_menu(self,_=None):
        return self.post_chain_menu(self.tree.winfo_rootx()+18,self.tree.winfo_rooty()+28,self.node_id)

    def add_menu(self):
        menu=self.make_chain_menu(self.node_id+1 if self.node_id is not None else len(self.chain))
        try:
            menu.tk_popup(self.add_button.winfo_rootx(),self.add_button.winfo_rooty()+self.add_button.winfo_height())
        finally:
            menu.grab_release()

    def more_menu(self):
        return self.keyboard_menu()

    def add(self,kind,insert_at=None):
        if len(self.chain)>=model.MAX_NODES or kind not in self.modules:
            return
        self.snapshot()
        i=self.node_id+1 if self.node_id is not None else len(self.chain)
        if insert_at is not None:i=max(0,min(len(self.chain),insert_at))
        self.chain.insert(i,model.new_node(kind,self.modules,self.button["processingSampleRate"]))
        self.node_id=i
        self.chain_changed()
        self.tree.focus_set()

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
        if row and self.tree.identify_column(event.x)=="#1":
            self.tree.selection_set(row)
            self.select_node()
            self.bypass()
            self.tree.focus_set()
            return "break"
        self.drag_origin=(int(row),event.y) if row else None

    def drag_motion(self,event):
        if self.drag_origin and abs(event.y-self.drag_origin[1])>6:
            self.tree.configure(cursor="fleur")
            if event.y<24:self.tree.yview_scroll(-1,"units")
            elif event.y>self.tree.winfo_height()-24:self.tree.yview_scroll(1,"units")
            row=self.tree.identify_row(event.y)
            bbox=self.tree.bbox(row) if row else ()
            if bbox:
                y=bbox[1]+(bbox[3] if event.y>bbox[1]+bbox[3]/2 else 0)
            else:
                last=self.tree.get_children()[-1] if self.tree.get_children() else None
                last_box=self.tree.bbox(last) if last else ()
                y=24 if event.y<24 or not last_box else last_box[1]+last_box[3]
            self.drop_line.place(x=0,y=min(self.tree.winfo_height()-2,y),relwidth=1)
            self.drop_line.lift()
            return "break"

    def drag_end(self,event):
        origin=self.drag_origin
        self.drag_origin=None
        self.tree.configure(cursor="")
        self.drop_line.place_forget()
        if not origin or abs(event.y-origin[1])<=6:
            return
        row=self.tree.identify_row(event.y)
        bbox=self.tree.bbox(row) if row else ()
        if not row and event.y<24:
            target=ui_logic.drop_index(origin[0],0,False,len(self.chain))
        else:
            target=ui_logic.drop_index(origin[0],int(row) if row else None,
                                       bool(bbox and event.y>bbox[1]+bbox[3]/2),len(self.chain))
        if target is not None:self.reorder(origin[0],target)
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
            self.set_source(self.capture_path,"Microphone recording",seconds=recorder.buffer.seconds)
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
        self.set_source(target,source.name,original=source,seconds=result.seconds)
        if previous is not None and previous.parent == target.parent and previous.name.startswith("import-"):
            previous.unlink(missing_ok=True)
        if play_mode:
            self.audition(play_mode)

    def set_source(self,path,label,original=None,seconds=None):
        self.source=path
        self.source_seconds=seconds
        self.original_source=original
        self.input_view=None
        self.source_label.configure(text=label[:34])
        self.invalidate()
        self.show_inspector()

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
        self.refresh_transport()

    def refresh_transport(self):
        if hasattr(self,"dry_button"):
            self.dry_button.configure(text="■ Pre-FX" if self.playing and self.last_mode=="dry" else "▶ Pre-FX")
            self.wet_button.configure(text="■ Wet" if self.playing and self.last_mode=="wet" else "▶ Wet")
            self.dry_button.configure(style="Accent.TButton" if self.playing and self.last_mode=="dry" else "TButton")
            self.wet_button.configure(style="TButton" if self.playing and self.last_mode=="dry" else "Accent.TButton")

    def invalidate(self,light=False):
        redraw=not light or self.result is not None
        self.cancel_pending()
        self.cancel_job()
        self.stop_playback()
        self.result=None
        if self.input_view:
            self.input_view=dict(self.input_view,trim=None)
        for folder in self.render_root.iterdir():
            shutil.rmtree(folder,ignore_errors=True)
        self.refresh_info(redraw=redraw)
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
        if self.playing and self.last_mode==mode:
            self.stop()
            return
        self.last_mode=mode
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
            self.last_mode=mode
            self.refresh_transport()
            self.status_text("Playing pre-effect audio" if mode=="dry" else "Playing wet audio")
            self.play_timer=self.root.after(max(1,round(n/m["outputRate"]*1000)),self.play_finished)
        except (RuntimeError,OSError) as err:
            self.status_text(f"Playback failed: {err}")

    def play_finished(self):
        self.play_timer=None
        self.playing=False
        self.refresh_transport()
        self.status_text("Preview ready")

    def release_space(self,_=None):
        # Windows sends repeated KeyPress events while held; X11 can emit
        # adjacent release/press pairs. An idle-deferred release handles both.
        if self.space_release_job is not None:self.root.after_cancel(self.space_release_job)
        self.space_release_job=self.root.after_idle(self.clear_space)
        return "break"

    def clear_space(self):
        self.space_release_job=None
        self.space_down=False

    def check_focus(self):
        if self.root.focus_displayof() is None:
            self.space_down=False

    def space(self,event=None):
        if self.space_release_job is not None:
            self.root.after_cancel(self.space_release_job)
            self.space_release_job=None
        if self.space_down:return "break"
        self.space_down=True
        action=ui_logic.play_action(has_source=bool(self.source),playing=self.playing,
                   queued=self.play_when_ready is not None,recording=self.recorder is not None,
                   importing=self.import_job is not None)
        focused=self.root.focus_get()
        if action=="play" and focused is not None and isinstance(focused,ttk.Entry):
            # Commit the numeric edit so playback auditions the shown parameter.
            for key,(_,var,*_) in list(self.parameter_controls.items()):
                if str(focused.cget("textvariable"))==str(var):
                    self.commit_entry(key,var)
                    break
        if action=="stop":self.stop()
        elif action=="play":self.audition(self.last_mode)
        else:self.status_text("Record or import audio to play")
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

