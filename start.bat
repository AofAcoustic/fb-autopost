@echo off
chcp 65001 >nul
cd /d "%~dp0"
title fb-autopost

where git >nul 2>nul
if not errorlevel 1 (
  rem A locally edited style.md blocks updates: back it up, then restore it
  git diff --quiet -- style.md
  if errorlevel 1 (
    copy /y style.md style.backup.md >nul
    git checkout -- style.md
    echo [fb-autopost] Your old style.md was saved as style.backup.md
  )
  git pull --ff-only -q
)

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
.venv\Scripts\python -m streamlit run app.py
pause
