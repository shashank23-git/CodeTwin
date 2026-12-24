@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "desktop.py" (
    echo Extract the entire CodeTwin-Desktop folder before starting.
    goto failed
)
node -e "process.exit(Number(process.versions.node.split('.')[0]) >= 18 ? 0 : 1)" >nul 2>&1
if errorlevel 1 (
    echo CodeTwin requires Node.js 18 or newer on PATH.
    goto failed
)
set "runtime=py -3"
%runtime% -c "import sys, tkinter; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto launch
set "runtime=python"
%runtime% -c "import sys, tkinter; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo CodeTwin requires Python 3.11 or newer with tkinter.
    goto failed
)
:launch
%runtime% -B "desktop.py"
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
pause
exit /b 1
