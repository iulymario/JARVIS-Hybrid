@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Lipseste mediul virtual .venv. Consulta README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" "%~dp0jarvis.py" %*
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" pause
exit /b %JARVIS_EXIT%
