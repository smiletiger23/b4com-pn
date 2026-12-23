@echo off
cd /d "%~dp0"
if "%~1"=="" (echo Drop an XLSX catalog onto this file & pause & exit /b 1)
"%LocalAppData%\Programs\Python\Python312\python.exe" -B -X utf8 -m scripts.import_catalog "%~1"
pause
