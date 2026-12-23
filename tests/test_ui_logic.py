"""Model-only UI tests, runnable without a display."""
import pathlib
import sys
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"windows"))
import ui_logic as ui
import model

def bank(chain, rate=24000, limit=16):
    return {"buttons":[{"id":0,"chain":chain,"processingSampleRate":rate}],"maxOutputSeconds":limit}
def param(key,lo,hi,integer=False):
    return {"id":key,"min":lo,"max":hi,"nyquistBound":False,"integer":integer}

class UILogic(unittest.TestCase):
    def test_sections(self):
        modules={"a":{"category":"distortion"},"b":{"category":"dynamics"},"c":{"category":"future"},"d":{"category":"distortion"}}
        groups=dict(ui.effect_groups(modules,lambda k:k))
        self.assertEqual(groups["Distortion"],["a","d"])
        self.assertEqual(groups["Dynamics"],["b"])
        self.assertEqual(groups["Future"],["c"])
    def test_drop(self):
        self.assertEqual(ui.drop_index(0,2,True,4),2)
        self.assertEqual(ui.drop_index(2,0,False,4),0)
        self.assertEqual(ui.drop_index(0,None,True,4),3)
        self.assertEqual(ui.drop_index(1,1,True,4),1)
        self.assertEqual(ui.drop_index(1,2,False,4),1)
        self.assertIsNone(ui.drop_index(4,None,False,4))
    def test_transport(self):
        options=dict(has_source=True,playing=False,queued=False,recording=False,importing=False)
        self.assertEqual(ui.play_action(**options),"play")
        for key in ("playing","queued","recording","importing"):
            self.assertEqual(ui.play_action(**{**options,key:True}),"stop")
        self.assertEqual(ui.play_action(**{**options,"has_source":False}),"empty")
    def test_repeat_and_downstream_capacity(self):
        chain=[{"type":"repeat","passes":1},{"type":"repeat","passes":2}]
        p=param("passes",1,8,True)
        g=ui.guided_range(p,bank(chain),0,0,4)
        self.assertEqual((g.low,g.high),(1,2))
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,4,full=True).high,8)
        chain.append({"type":"crop","start":0,"end":.1})
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,4).high,2)
        chain[1]["passes"]=8
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,4).reason,"Chain exceeds output capacity")
    def test_spectral_and_rate(self):
        chain=[{"type":"paulStretch","ratio":2}]
        p=param("ratio",1,64)
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,8).high,2)
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,.1).high,8)
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,.1,full=True).high,64)
        chain=[{"type":"rate","ratio":1},{"type":"repeat","passes":2}]
        p=param("ratio",.5,2)
        self.assertEqual(ui.guided_range(p,bank(chain),0,0,8).low,1)
    def test_inert_ranges(self):
        p=param("targetHz",50,48000)
        self.assertEqual(ui.guided_range(p,bank([{"type":"rateReduce","targetHz":3000}]),0,0,1).high,24000)
        p=param("windowMs",20,350)
        self.assertAlmostEqual(ui.guided_range(p,bank([{"type":"paulStretch","ratio":2}],48000),0,0,1).high,8192*1000/48000)
    def test_zero_log(self):
        for x in (0,1,15,100,1000,12000):
            self.assertAlmostEqual(model.slider_value(model.slider_position(x,0,12000,True),0,12000,True),x)

if __name__=="__main__":unittest.main()
