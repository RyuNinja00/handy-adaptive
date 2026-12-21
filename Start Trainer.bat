@echo off
setlocal DisableDelayedExpansion
title Handy Adaptive - keep this window open
pushd "%~dp0" || goto extract
if not exist "trainer\desktop.py" goto extract
echo Opening Handy Adaptive in your browser...
set "PYTHONUTF8=1"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
call :findpython
if defined runner goto start
if /I "%~1"=="--check" exit /b 1
echo.
echo This trainer needs 64-bit Python 3.10 through 3.13.
where winget >nul 2>&1 || goto manual
choice /C YN /M "Install Python 3.12 for this Windows user with WinGet"
if errorlevel 2 goto manual
winget install --exact --id Python.Python.3.12 --scope user --architecture x64 --source winget
call :findpython
if not defined runner goto manual
:start
%runner% "trainer\desktop.py" "%~1"
if errorlevel 1 (
  if /I not "%~1"=="--check" pause
  popd
  exit /b 1
)
popd
exit /b
:findpython
set "runner="
for %%V in (312 313 311 310) do (
  if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
    call :probe "%LocalAppData%\Programs\Python\Python%%V\python.exe"
    if defined runner exit /b
  )
)
where py >nul 2>&1 && (
  for %%V in (3.12 3.13 3.11 3.10) do (
    call :probe py -%%V
    if defined runner exit /b
  )
)
where python >nul 2>&1 && call :probe python
exit /b
:probe
%* -c "import sys, venv, ensurepip; sys.exit(0 if sys.maxsize > 2**32 and (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1
if not errorlevel 1 set runner=%*
exit /b
:manual
echo Install the 64-bit Windows version of Python 3.12 from https://www.python.org/downloads/windows/
echo Keep pip and Tcl/Tk enabled. Then double-click Start Trainer again.
pause
exit /b 1
:extract
echo Right-click the downloaded ZIP, choose Extract All, then run Start Trainer inside the extracted folder.
pause
exit /b 1
