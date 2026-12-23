# Audio import dependencies

The Windows distribution uses unmodified, dynamically loaded libsndfile 1.2.2
from the SoundFile 0.13.1 platform wheel. The Python wrapper is BSD licensed;
the bundled library is LGPL-2.1 licensed. NumPy is BSD licensed. The wheel's
license files and libsndfile COPYING are retained in the installed distribution.
Users may replace the libsndfile DLL with a compatible build.

Upstream source and build files:
- SoundFile 0.13.1: https://github.com/bastibe/python-soundfile/tree/0.13.1
- SoundFile wheel source: https://pypi.org/project/soundfile/0.13.1/#files
- libsndfile 1.2.2: https://github.com/libsndfile/libsndfile/releases/tag/1.2.2
- NumPy 2.2.6: https://github.com/numpy/numpy/tree/v2.2.6

The PyInstaller build retains package metadata and collected library files;
the separately loaded DLL is not merged into the editor executable.
