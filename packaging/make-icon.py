"""Derive the application icon from the approved original logo, without lettering."""
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parents[1]
with Image.open(root / "assets/logo.png") as original:
    # Top 97% of the skull's bounding square; the wordmark starts below y=955.
    icon = original.crop((144, 0, 1104, 960)).convert("RGBA")
    icon = icon.resize((256,256), Image.Resampling.LANCZOS)
    output = root / "build" / "slave-beast.ico"
    output.parent.mkdir(exist_ok=True)
    icon.save(output, sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
