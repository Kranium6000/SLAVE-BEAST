"""Decode real compressed fixtures, preserve precision, and enforce take limits."""
import pathlib
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"windows"))
from audio_import import decode

class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=pathlib.Path(self.temp.name)
        self.rate=48000
        t=np.arange(self.rate//4)/self.rate
        self.signal=np.column_stack([.5*np.sin(2*np.pi*440*t),.25*np.sin(2*np.pi*660*t)]).astype(np.float32)
    def tearDown(self):
        self.temp.cleanup()
    def test_formats(self):
        for fmt, subtype, ext, lossy in [
                ("WAV","FLOAT","wav",False),("AIFF","PCM_24","aiff",False),
                ("FLAC","PCM_24","flac",False),("OGG","VORBIS","ogg",True),
                ("OGG","OPUS","opus",True),("MP3","MPEG_LAYER_III","mp3",True),
                ("CAF","PCM_24","caf",False),("AU","PCM_16","au",False)]:
            with self.subTest(format=fmt, subtype=subtype):
                source=self.path/f"Ljud ö.{ext}"
                out=self.path/f"decoded-{ext}.wav"
                sf.write(str(source),self.signal,self.rate,format=fmt,subtype=subtype)
                before=source.read_bytes()
                result=decode(source,out,1)
                data,rate=sf.read(str(out),dtype="float32",always_2d=True)
                self.assertEqual(rate,self.rate)
                self.assertEqual(result.channels,2)
                self.assertEqual(sf.info(str(out)).subtype,"FLOAT")
                self.assertFalse(result.truncated)
                self.assertEqual(source.read_bytes(),before)
                self.assertGreater(len(data),self.rate//5)
                if not lossy:
                    self.assertEqual(len(data),len(self.signal))
                    np.testing.assert_allclose(data,self.signal,atol=4e-5)
                else:
                    self.assertGreater(np.max(np.abs(data)),.2)
    def test_limit_and_multichannel(self):
        source=self.path/"multi.wav"
        out=self.path/"mono.wav"
        data=np.column_stack([self.signal,self.signal])
        sf.write(str(source),data,self.rate,subtype="FLOAT")
        result=decode(source,out,.1)
        self.assertTrue(result.truncated)
        self.assertEqual(result.frames,4800)
        self.assertEqual(result.channels,1)
        audio,_=sf.read(str(out),dtype="float32")
        np.testing.assert_allclose(audio,data[:4800].mean(axis=1),atol=1e-7)
        with self.assertRaises(ValueError):
            decode(source,out,1)
        self.assertTrue(out.exists())
        with self.assertRaises(ValueError):
            decode(source,source,1)
    def test_corrupt_empty_cancelled(self):
        source=self.path/"bad.mp3"
        source.write_bytes(b"not audio")
        out=self.path/"out.wav"
        with self.assertRaises(Exception):
            decode(source,out,1)
        self.assertFalse(out.exists())
        source=self.path/"empty.wav"
        sf.write(str(source),np.empty(0,np.float32),48000)
        with self.assertRaises(ValueError):
            decode(source,out,1)
        self.assertFalse(out.exists())
        source=self.path/"valid.wav"
        sf.write(str(source),self.signal,self.rate)
        with self.assertRaises(InterruptedError):
            decode(source,out,1,cancelled=lambda: True)
        self.assertFalse(out.exists())
    def test_hot_float_and_exact_limit(self):
        source=self.path/"hot.wav"
        out=self.path/"converted.wav"
        signal=np.full(800,1.3,np.float32)
        sf.write(str(source),signal,8000,subtype="FLOAT")
        result=decode(source,out,.1)
        self.assertFalse(result.truncated)
        data,_=sf.read(str(out),dtype="float32")
        np.testing.assert_array_equal(data,signal)

if __name__=="__main__":
    unittest.main()
