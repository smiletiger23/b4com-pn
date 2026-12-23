@echo off
cd /d "%~dp0"
"%LocalAppData%\Programs\Python\Python312\python.exe" -B -X utf8 webapp.py
if errorlevel 1 pause

  