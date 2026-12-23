@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.pack\Scripts\python.exe"
if not exist "%PY%" (
    echo Build environment missing: .pack\Scripts\python.exe
    exit /b 1
)
"%PY%" -B -X utf8 -m scripts.build_release %*
exit /b %errorlevel%
