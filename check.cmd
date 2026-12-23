@echo off
setlocal
cd /d "%~dp0"
set "PY=%LocalAppData%\Programs\Python\Python312\python.exe"
set "PYTHONDONTWRITEBYTECODE=1"
set "RUNTIME=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node"
if exist "%RUNTIME%\bin\node.exe" set "PATH=%RUNTIME%\bin;%PATH%"
if exist "%RUNTIME%\node_modules\playwright" set "NODE_PATH=%RUNTIME%\node_modules;%NODE_PATH%"
"%PY%" -V || goto fail
"%PY%" -X utf8 -m unittest discover -s tests || goto fail
for %%F in (static\*.js mpn_decoder\*.js tests\*.cjs) do node --check "%%F" || goto fail
"%PY%" -X utf8 check_web.py %2 || goto fail
echo All checks passed.
goto done
:fail
echo Check failed.
if /i not "%~1"=="--quiet" pause
exit /b 1
:done
if /i not "%~1"=="--quiet" pause
exit /b 0
