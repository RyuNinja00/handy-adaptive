@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not exist "research\lab.py" goto missing
echo Handy Adaptive 0.23.0 - private development tools
echo.
echo 1  Create an offline report for Glimmer Workshop
echo 2  Create report and host optional local MCP tools
echo 3  Run preservation and release checks only
echo 4  Exit
choice /C 1234 /N /M "Select 1, 2, 3 or 4: "
if errorlevel 4 goto done
set "action=verify"
if not errorlevel 3 set "action=serve"
if not errorlevel 2 set "action=audit"
for %%V in (312 313 311 310) do (
  if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
    "%LocalAppData%\Programs\Python\Python%%V\python.exe" -I -B research\lab.py %action%
    goto finish
  )
)
for %%V in (3.12 3.13 3.11 3.10) do (
  py -%%V -I -B -c "import tkinter" >nul 2>&1
  if not errorlevel 1 (
    py -%%V -I -B research\lab.py %action%
    goto finish
  )
)
python -I -B -c "import tkinter,sys;assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 goto missing
python -I -B research\lab.py %action%
goto finish
:missing
echo Extract the full development ZIP first. Python 3.10+ with Tcl/Tk is required.
:finish
pause
:done
popd
endlocal
