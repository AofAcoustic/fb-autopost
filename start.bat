@echo off
chcp 65001 >nul
cd /d "%~dp0"
title fb-autopost

where git >nul 2>nul && git pull --ff-only -q

if not exist .venv\Scripts\python.exe (
  echo [fb-autopost] First run: installing, please wait...
  python -m venv .venv
  if errorlevel 1 (
    echo Python not found. Install it from https://www.python.org/downloads/ and tick "Add Python to PATH".
    pause
    exit /b 1
  )
)

.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt
.venv\Scripts\python -m streamlit run ui.py
pause
