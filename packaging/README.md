# Windows releases

The app distribution version is `windows/version.py` (0.12.3 currently).
The shared DSP engine remains 0.12. A package includes editor, renderer,
PortAudio, SoundFile/libsndfile, NumPy, Python/Tk and factory banks. User banks and settings are never
part of the installer directory. Initial package is unsigned.

- Windows x64: Python 3.12, VS 2022 C++ toolchain, CMake, Inno Setup 6.
- Install pinned bundling deps: `python -m pip install -r windows/requirements-build.txt`.
- Run `./packaging/build-windows.ps1`. Runs CTest, updater tests, frozen-runtime
  smoke check and creates installer in release/.
- CI publishes a stable GitHub Release only after the Windows build passes.
  Increment APP_VERSION on each release; already published versions are not
  replaced. A push or manual workflow run can build an artifact.
- The updater accepts strictly newer stable three-component versions,
  exact repository installer name and HTTPS URL, a bounded size and the
  SHA-256 digest returned by GitHub. It downloads to a separate user data
  directory, then asks before launching. This is integrity verification
  via GitHub, not independent code signing.
- A public repository is needed for anonymous in-app update checks/downloads.
- Manual acceptance: install v0.12.1 on Windows, record/import WAV, render,
  play, save a bank, then release v0.12.2 and verify update plus bank reopen.

The Windows executable, installer and Tk window use the same seven-size icon generated from the existing logo, cropped above the wordmark. See [Third-party notices](../docs/THIRD_PARTY_AUDIO.md).
