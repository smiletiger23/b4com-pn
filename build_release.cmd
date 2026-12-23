@echo off
setlocal
set "PY=%~dp0.pack\Scripts\python.exe"
if not exist "%PY%" (
    echo Build environment missing: .pack\Scripts\python.exe
    exit /b 1
)
"%PY%" -B -X utf8 "%~dp0build_release.py" %*
exit /b %errorlevel%
