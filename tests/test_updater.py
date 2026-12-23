import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"windows"))
import updater
import paths

PAYLOAD=b"verified fake installer"
VER="0.13.0"
URL=f"{updater.RELEASES_URL}/download/v{VER}/{updater.installer_name(VER)}"

def metadata():
    return {"tag_name":"v"+VER,"draft":False,"prerelease":False,"assets":[{
        "name":updater.installer_name(VER),"size":len(PAYLOAD),
        "digest":"sha256:"+hashlib.sha256(PAYLOAD).hexdigest(),"browser_download_url":URL}]}

class Response(io.BytesIO):
    def __init__(self,data=PAYLOAD,url="https://release-assets.githubusercontent.com/test"):
        super().__init__(data)
        self.url=url
    def geturl(self):
        return self.url

class UpdateTests(unittest.TestCase):
    def test_versions(self):
        self.assertGreater(updater.version_tuple("v0.12.10"),updater.version_tuple("0.12.9"))
        for bad in ("v1.2","v1.2.3-beta","../1.2.3",None):
            with self.assertRaises(ValueError):
                updater.version_tuple(bad)
    def test_metadata(self):
        d=metadata()
        self.assertIsNone(updater.parse_release(d,VER))
        self.assertEqual(updater.parse_release(d,"0.12.1").url,URL)
        for key in ("draft","prerelease"):
            d=metadata(); d[key]=True
            self.assertIsNone(updater.parse_release(d,"0.12.1"))
        for key,val in (("size",True),("size",0),("size",updater.MAX_INSTALLER+1),
                        ("digest",None),("browser_download_url","https://evil.example/x")):
            d=metadata(); d["assets"][0][key]=val
            with self.assertRaises(ValueError):
                updater.parse_release(d,"0.12.1")
    def test_download(self):
        r=updater.parse_release(metadata(),"0.12.1")
        with tempfile.TemporaryDirectory() as folder:
            p=updater.download(r,folder,opener=lambda *a,**k:Response())
            self.assertEqual(p.read_bytes(),PAYLOAD)
            for data,url in ((b"X"*len(PAYLOAD),"https://github.com/x"),
                             (PAYLOAD+b"X","https://github.com/x"),
                             (PAYLOAD[:-1],"https://github.com/x"),
                             (PAYLOAD,"https://evil.example/x")):
                before=set(Path(folder).iterdir())
                with self.assertRaises(ValueError):
                    updater.download(r,folder,opener=lambda *a,**k:Response(data,url))
                self.assertEqual(set(Path(folder).iterdir()),before)
    def test_settings(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/"data"
            with patch.object(paths,"DATA",base),patch.object(paths,"SETTINGS",base/"settings.json"):
                self.assertEqual(paths.read_settings(),{})
                paths.write_settings({"lastBank":"Test.json"})
                self.assertEqual(paths.read_settings(),{"lastBank":"Test.json"})
                paths.SETTINGS.write_text("invalid")
                self.assertEqual(paths.read_settings(),{})

if __name__=="__main__":
    unittest.main()
