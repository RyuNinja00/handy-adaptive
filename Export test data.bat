@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
echo Optional private test export. Close the trainer first.
echo Includes labels, timing, script movements and visual features.
echo No media, notes, filenames, credentials or automatic uploads.
choice /M "Create or replace Trainer-test-data.zip in this folder"
if errorlevel 2 goto done
set "PYTHONUTF8=1"
".hybrid\venv\Scripts\python.exe" trainer\regression28.py
if errorlevel 1 echo Export failed. Check that setup is complete and the cache is available.
pause
:done
popd
