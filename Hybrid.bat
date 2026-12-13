@echo off
setlocal
title Handy Adaptive hybrid trainer
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3.12 -V >nul 2>nul
  if errorlevel 1 (py trainer\hybrid_setup.py) else (py -3.12 trainer\hybrid_setup.py)
) else (
  python trainer\hybrid_setup.py
)
pause
