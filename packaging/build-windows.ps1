$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
function Run([scriptblock] $Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Command" }
}
$Version = (python -c "import sys; sys.path.insert(0,'windows'); from version import APP_VERSION; print(APP_VERSION)").Trim()
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version" }
Run { cmake -S . -B build -A x64 -DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded }
Run { cmake --build build --config Release --parallel }
Run { ctest --test-dir build -C Release --output-on-failure }
Run { python -m unittest discover -s tests -p test_updater.py }
Run { python -m unittest discover -s tests -p test_audio_import.py }
Run { python -m unittest discover -s tests -p test_ui_logic.py }
Run { python tests/test_ui_smoke.py build/Release/slave-beast-render.exe }
Run { python packaging/make-icon.py }
Run { python -m PyInstaller --noconfirm --clean --onedir --windowed --name 'SLAVE BEAST' --icon 'build/slave-beast.ico' --add-data 'build/slave-beast.ico;assets' --add-data 'docs;docs' --collect-all _soundfile_data --copy-metadata soundfile --copy-metadata numpy --collect-all sounddevice --collect-all _sounddevice_data --hidden-import _cffi_backend windows/editor.py }
Copy-Item 'build/Release/slave-beast-render.exe' 'dist/SLAVE BEAST/'
$Report = Join-Path (Get-Location) 'build/frozen-smoke.json'
Remove-Item $Report -ErrorAction SilentlyContinue
$Process = Start-Process -FilePath 'dist/SLAVE BEAST/SLAVE BEAST.exe' -ArgumentList @('--self-test', ('"' + $Report + '"')) -PassThru
if (!$Process.WaitForExit(60000)) { $Process.Kill(); throw 'Frozen self-test timed out' }
if ($Process.ExitCode -ne 0 -or !(Test-Path $Report)) { throw 'Frozen self-test failed' }
$Smoke = Get-Content $Report -Raw | ConvertFrom-Json
if ($Smoke.version -ne $Version -or $Smoke.effects -lt 57 -or !$Smoke.portaudio -or !$Smoke.libsndfile) { throw 'Unexpected frozen runtime' }
$ISCC = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe'
if (!(Test-Path $ISCC)) { throw 'Install Inno Setup 6 before building.' }
Run { & $ISCC "/DAppVersion=$Version" 'packaging/slave-beast.iss' }
$Installer = "release/SLAVE-BEAST-$Version-Setup-x64.exe"
if (!(Test-Path $Installer)) { throw 'Installer is missing' }
Get-FileHash $Installer -Algorithm SHA256
