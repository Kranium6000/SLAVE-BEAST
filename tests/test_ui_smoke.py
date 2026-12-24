"""Windows CI: instantiate and exercise the real Tk editor, without audio hardware."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch
from collections import Counter

root_dir=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root_dir/"windows"))
import editor, model, paths, ui_logic

renderer=str(Path(sys.argv[1]).resolve())
rates,modules=model.catalog(renderer,require_preview=True)
with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    with patch.object(paths,"read_settings",return_value={}),patch.object(paths,"write_settings"):
        root=tk.Tk()
        errors=[]
        root.report_callback_exception=lambda t,v,tb: errors.append(str(v))
        root.geometry("1260x820")
        app=editor.Editor(root,renderer,rates,modules)
        root.update()
        assert app.node_id is None and not app.chain
        # The menu is populated from the actual DSP catalog, not a second list.
        menu=app.make_chain_menu(0)
        categories={}
        for i in range(menu.index("end")+1):
            label=menu.entrycget(i,"label")
            sub=root.nametowidget(menu.entrycget(i,"menu"))
            categories[label]=sub
        assert set(categories)==set(label for label,_ in ui_logic.effect_groups(modules,editor.title))
        labels=Counter(sub.entrycget(i,"label") for sub in categories.values()
                       for i in range(sub.index("end")+1))
        assert labels==Counter(editor.title(k) for k in modules)
        spectral=categories["Spectral"]
        index=next(i for i in range(spectral.index("end")+1) if spectral.entrycget(i,"label")=="Paulstretch")
        spectral.invoke(index)
        root.update()
        assert app.chain[0]["type"]=="paulStretch"
        assert app.chain[0]["wetMix"]==100 and "wetMix" in app.parameter_controls
        assert app.set_parameter("wetMix",55)
        assert app.chain[0]["wetMix"]==55
        app.reset_param("wetMix")
        assert app.chain[0]["wetMix"]==100
        assert app.parameter_guides["ratio"].high <= 2
        app.slide("ratio",1)
        assert app.chain[0]["ratio"]<=2
        # Exact entry is unrestricted, Full range must preserve it.
        assert app.set_parameter("ratio",12)
        assert app.chain[0]["ratio"]==12
        app.full_range.set(True);app.toggle_range()
        assert app.parameter_guides["ratio"].high==64 and app.chain[0]["ratio"]==12
        app.full_range.set(False);app.toggle_range()
        assert app.chain[0]["ratio"]==12
        app.add("hardClip",1);app.add("compressor",2)
        app.reorder(2,0)
        assert [x["type"] for x in app.chain]==["compressor","paulStretch","hardClip"]
        app.duplicate();assert len(app.chain)==4
        app.bypass();assert app.chain[app.node_id]["bypass"]
        app.delete();assert len(app.chain)==3
        app.undo();assert len(app.chain)==4
        app.redo();assert len(app.chain)==3
        app.node_id=1;app.refresh()
        root.update()
        # Budget text is meaningful without color, including >100%.
        fake_metrics={"nodes":[],"timingMs":{"dsp":0.9,"total":64.4},
                      "outputSamples":48000,"outputRate":48000,"outputEnvelope":[],
                      "processingRate":24000,"tailSamples":24000}
        prediction={"scenarios":{"middle":{"ms":1310,"stageMs":{"outputSrc":1200,"node:0:echo":110}}},
                    "bufferBytesTotal":int(5.5*2**20)}
        with patch.object(editor.esp_budget,"for_preview",return_value=prediction):
            app.result={"metrics":fake_metrics}
            app.refresh_info()
            assert app.timing.cget("text")=="1310 / 1000 ms"
            assert app.budget_state.cget("text")=="131% · Over"
            assert app.budget_bar.target==1
            with patch.object(editor.messagebox,"showinfo") as info:
                app.show_budget_details()
                assert "Rate conversion / copy:  1200 ms" in info.call_args.args[1]
            app.result=None
            app.refresh_info()
            assert app.budget_state.cget("text")=="Awaiting preview"
            assert app.budget_bar.target==0
        with patch.object(editor,"LevelDialog") as dialog:
            dialog.return_value.result={"inputRmsDb":-24,"outputRmsDb":-26}
            app.edit_levels()
            assert app.button["inputRmsDb"]==-24 and app.button["outputRmsDb"]==-26
            assert "(2)" in app.level_button.cget("text")
            app.undo()
            assert app.button.get("inputRmsDb") is None
            app.node_id=1;app.refresh();root.update()
        # Check that widgets carry our first-priority transport binding.
        def children(w):
            yield w
            for c in w.winfo_children():yield from children(c)
        for w in children(root):
            assert w.bindtags()[0]==editor.TRANSPORT_TAG or isinstance(w,tk.Menu),w
        entry=next(w for w in children(app.inspector) if isinstance(w,editor.ttk.Entry))
        calls=[]
        app.source=folder/"fake.wav"
        with patch.object(app,"audition",side_effect=lambda mode:calls.append(("play",mode))),patch.object(app,"stop",side_effect=lambda:calls.append(("stop",None))):
            for widget in (app.wet_button,entry,app.slider_widgets["ratio"],app.tree):
                widget.focus_force()
                root.update()
                widget.event_generate("<KeyPress-space>")
                widget.event_generate("<KeyPress-space>") # held key: only one action
                widget.event_generate("<KeyRelease-space>")
                root.update()
            assert calls==[("play","wet")]*4,calls
            app.playing=True;app.space();app.release_space();root.update()
            assert calls[-1]==("stop",None)
            app.playing=False
            app.play_when_ready="wet";app.space();app.release_space();root.update()
            assert calls[-1]==("stop",None)
            app.play_when_ready=None
        app.source=None
        root.geometry("960x660")
        root.update()
        assert app.tree.winfo_height()>60 and app.inspector_scroll.canvas.winfo_height()>60
        assert app.trim_toggle.winfo_ismapped() and app.level_button.winfo_ismapped() and app.budget_bar.winfo_ismapped()
        assert app.wet_button.winfo_ismapped() and app.update_button.winfo_ismapped(),(
            root.geometry(),app.wet_button.winfo_ismapped(),app.update_button.winfo_ismapped())
        # Save both sizes if the CI desktop is available.
        try:
            from PIL import ImageGrab
            x,y=root.winfo_rootx(),root.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(root_dir/"build"/"editor-ui-small.png")
        except Exception as exc:
            print("Small screenshot unavailable:",exc)
        assert not errors,errors
        # Save a UI snapshot for human review if desktop capture is available.
        try:
            from PIL import ImageGrab
            root.geometry("1260x820");root.update()
            x,y=root.winfo_rootx(),root.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(root_dir/"build"/"editor-ui.png")
        except Exception as exc:
            print("Screenshot unavailable:",exc)
        app.shutdown()
print("Actual Tk editor menu, guide, reorder, undo/redo, transport and layout: PASS")

