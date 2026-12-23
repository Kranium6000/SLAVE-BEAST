"""Small modal modulation editor, with draggable normalized envelope points."""
import copy
import math
import tkinter as tk
from tkinter import ttk
import model

SOURCES = {
    "Envelope":"envelope", "Sine LFO":"sine", "Triangle LFO":"triangle",
    "Saw LFO":"saw", "Square LFO":"square", "Random hold":"randomHold",
    "Random smooth":"randomSmooth", "Envelope follower":"follower"
}
CURVES = {"Linear":"linear", "Smooth":"smooth", "Exponential":"exponential"}
BG="#232731"
FG="#e7e9ed"
DIM="#9ca4b3"
ACCENT="#ed7787"


def edit_lane(parent, title, lane, value, lo, hi, unit):
    """Return (accepted, lane or None). Cancel is not an edit."""
    old=copy.deepcopy(lane or model.default_modulation(value,lo,hi))
    points=copy.deepcopy(old["points"] or [[0,0],[1,1]])
    win=tk.Toplevel(parent)
    win.title("Modulation — "+title)
    win.configure(bg="#191c23")
    win.transient(parent)
    win.resizable(True,False)
    outer=ttk.Frame(win,padding=16,style="Panel.TFrame")
    outer.pack(fill="both",expand=True)
    source=tk.StringVar(value=next(k for k,v in SOURCES.items() if v==old["source"]))
    curve=tk.StringVar(value=next(k for k,v in CURVES.items() if v==old["curve"]))
    vars={key:tk.StringVar(value=str(old[key])) for key in
          ("from","to","frequencyHz","seed","attackMs","releaseMs","sensitivity")}
    ttk.Label(outer,text=title,font=("Segoe UI",15,"bold"),style="Panel.TLabel").pack(anchor="w",pady=(0,8))
    selector=ttk.Combobox(outer,textvariable=source,state="readonly",values=list(SOURCES))
    selector.pack(fill="x")
    ranges=ttk.Frame(outer,style="Panel.TFrame")
    ranges.pack(fill="x",pady=8)
    for j,key in enumerate(("from","to")):
        ttk.Label(ranges,text=f"{key.title()} ({unit or 'value'})",style="Panel.TLabel").grid(row=0,column=2*j,padx=(0,6))
        ttk.Entry(ranges,textvariable=vars[key],width=12).grid(row=0,column=2*j+1,padx=(0,12))
    ttk.Label(outer,text=f"Valid range: {lo:.5g} to {hi:.5g}. Endpoints may be inverted.",
              style="Dim.TLabel").pack(anchor="w")
    canvas=tk.Canvas(outer,bg=BG,height=178,width=470,highlightthickness=0)
    canvas.pack(fill="x",pady=(10,3))
    hint=ttk.Label(outer,style="Dim.TLabel")
    hint.pack(anchor="w",pady=(0,8))
    settings=ttk.Frame(outer,style="Panel.TFrame")
    settings.pack(fill="x")
    rows={}
    for i,(key,label) in enumerate((("curve","Curve"),("frequencyHz","Rate (Hz)"),("seed","Seed"),
                 ("attackMs","Attack (ms)"),("releaseMs","Release (ms)"),("sensitivity","Sensitivity"))):
        row=ttk.Frame(settings,style="Panel.TFrame")
        row.grid(row=i,column=0,sticky="ew",pady=2)
        ttk.Label(row,text=label,width=19,style="Panel.TLabel").pack(side="left")
        if key=="curve":ttk.Combobox(row,textvariable=curve,values=list(CURVES),state="readonly",width=18).pack(side="left")
        else:ttk.Entry(row,textvariable=vars[key],width=20).pack(side="left")
        rows[key]=row
    error=ttk.Label(outer,text="",foreground=ACCENT,wraplength=460)
    error.pack(anchor="w",pady=4)
    active=[None]
    result=[False,None]

    def plot_box():
        return 34,12,max(35,canvas.winfo_width()-12),max(13,canvas.winfo_height()-25)

    def xy(t,v):
        x0,y0,x1,y1=plot_box()
        return x0+t*(x1-x0),y1-v*(y1-y0)

    def uv(x,y):
        x0,y0,x1,y1=plot_box()
        return max(0,min(1,(x-x0)/(x1-x0))),max(0,min(1,(y1-y)/(y1-y0)))

    def env(t):
        j=next((i for i in range(len(points)-1) if t<=points[i+1][0]),len(points)-2)
        a,b=points[j:j+2]
        f=(t-a[0])/(b[0]-a[0])
        if curve.get()=="Smooth":f=f*f*(3-2*f)
        if curve.get()=="Exponential":f=f*f
        return a[1]+(b[1]-a[1])*f

    def redraw(*_):
        canvas.delete("all")
        x0,y0,x1,y1=plot_box()
        for v in (0,.25,.5,.75,1):
            x,y=xy(0,v)
            canvas.create_line(x0,y,x1,y,fill="#363c48")
            if v in (0,1):canvas.create_text(x0-8,y,text=f"{v:g}",anchor="e",fill=DIM)
        for t in (0,.25,.5,.75,1):
            x,y=xy(t,0)
            canvas.create_line(x,y0,x,y1,fill="#363c48")
        s=SOURCES[source.get()]
        if s=="follower":
            canvas.create_text((x0+x1)/2,(y0+y1)/2,text="Input-dependent envelope",fill=DIM)
            return
        if s.startswith("random"):
            canvas.create_text((x0+x1)/2,(y0+y1)/2,text="Seeded random · changes at the set rate",fill=DIM)
            return
        graph=[]
        for i in range(201):
            t=i/200
            if s=="envelope":v=env(t)
            elif s=="sine":v=.5-.5*math.cos(2*math.pi*t)
            elif s=="triangle":v=1-abs(2*t-1)
            elif s=="saw":v=t
            else:v=0 if t<.5 else 1
            graph.extend(xy(t,v))
        canvas.create_line(*graph,fill=ACCENT,width=2)
        canvas.create_text(x0,y1+12,text="Start" if s=="envelope" else "0",anchor="w",fill=DIM)
        canvas.create_text(x1,y1+12,text="End" if s=="envelope" else "1 cycle",anchor="e",fill=DIM)
        if s=="envelope":
            for j,(t,v) in enumerate(points):
                x,y=xy(t,v);r=5 if j==active[0] else 4
                canvas.create_oval(x-r,y-r,x+r,y+r,fill=ACCENT,outline=FG if j==active[0] else ACCENT)

    def nearest(event):
        d,j=min((math.hypot(event.x-xy(t,v)[0],event.y-xy(t,v)[1]),j) for j,(t,v) in enumerate(points))
        return j if d<12 else None

    def press(event):
        if SOURCES[source.get()]!="envelope":return
        j=nearest(event)
        if j is None and len(points)<16:
            t,v=uv(event.x,event.y)
            if .005<t<.995 and all(abs(t-p[0])>.005 for p in points):
                j=next(i for i,p in enumerate(points) if p[0]>t)
                points.insert(j,[t,v])
        active[0]=j
        redraw()

    def drag(event):
        if SOURCES[source.get()]!="envelope" or active[0] is None:return
        j=active[0];t,v=uv(event.x,event.y)
        if j==0:t=0
        elif j==len(points)-1:t=1
        else:t=max(points[j-1][0]+.001,min(points[j+1][0]-.001,t))
        points[j]=[t,v]
        redraw()

    def delete(event):
        if SOURCES[source.get()]!="envelope":return
        j=nearest(event)
        if j is not None and 0<j<len(points)-1:
            points.pop(j);active[0]=None;redraw()

    def change(*_):
        s=SOURCES[source.get()]
        keys={"curve"} if s=="envelope" else {"attackMs","releaseMs","sensitivity"} if s=="follower" else {"frequencyHz"}
        if s.startswith("random"):keys.add("seed")
        for key,row in rows.items():
            if key in keys:row.grid()
            else:row.grid_remove()
        hint.configure(text="Click to add · drag to edit · right click to remove (max 16 points)" if s=="envelope"
                       else "Input level drives the range" if s=="follower"
                       else "Frequency is cycles per second · output mapped to From / To")
        active[0]=None
        redraw()

    def apply():
        try:
            s=SOURCES[source.get()]
            data={"source":s,"curve":CURVES[curve.get()],"points":copy.deepcopy(points) if s=="envelope" else []}
            visible={"from","to"}
            if s=="follower":visible.update(("attackMs","releaseMs","sensitivity"))
            elif s!="envelope":
                visible.add("frequencyHz")
                if s.startswith("random"):visible.add("seed")
            for k,v in vars.items():data[k]=float(v.get()) if k in visible else old[k]
            result[1]=model.validate_modulation(data,lo,hi)
        except (ValueError,TypeError) as err:
            error.configure(text=str(err));return
        result[0]=True;win.destroy()

    def remove():
        result[:]=[True,None];win.destroy()

    actions=ttk.Frame(outer,style="Panel.TFrame")
    actions.pack(fill="x")
    if lane:ttk.Button(actions,text="Remove modulation",command=remove).pack(side="left")
    ttk.Button(actions,text="Cancel",command=win.destroy).pack(side="right")
    ttk.Button(actions,text="Apply",command=apply).pack(side="right",padx=8)
    canvas.bind("<Configure>",redraw)
    canvas.bind("<Button-1>",press);canvas.bind("<B1-Motion>",drag);canvas.bind("<Button-3>",delete)
    canvas.bind("<ButtonRelease-1>",lambda _:active.__setitem__(0,None))
    source.trace_add("write",change);curve.trace_add("write",redraw)
    win.bind("<Escape>",lambda _:win.destroy())
    change()
    win.update_idletasks()
    win.geometry(f"+{parent.winfo_rootx()+80}+{parent.winfo_rooty()+50}")
    win.grab_set();win.focus_set();parent.wait_window(win)
    return tuple(result)
