@echo off
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.10 or later with Tkinter, then run this launcher again.
    pause
    exit /b 1
)
py -3 windows\editor.py %*
if errorlevel 1 pause
