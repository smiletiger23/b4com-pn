@echo off
cd /d "%~dp0"
if "%~1"=="" (echo Drop an XLSX catalog onto this file & pause & exit /b 1)
"%LocalAppData%\Programs\Python\Python312\python.exe" -B -X utf8 import_catalog.py "%~1"
pause
