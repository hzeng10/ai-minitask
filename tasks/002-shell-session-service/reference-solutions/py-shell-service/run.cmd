@echo off
rem Wrapper (Windows): start the service, then run the task-provided grading driver.
rem NOTE: this reference server.py uses the Unix `pty` module and does NOT run on
rem Windows; this run.cmd is provided as a wrapper template only.
setlocal enabledelayedexpansion
set "HERE=%~dp0"

set "SESSIONS="
set "OUTDIR="
:parse
if "%~1"=="" goto endparse
if /I "%~1"=="--sessions"   (set "SESSIONS=%~2" & shift & shift & goto parse)
if /I "%~1"=="--output-dir" (set "OUTDIR=%~2"   & shift & shift & goto parse)
shift
goto parse
:endparse

rem Derive task root: <SESSIONS> = ...\inputs\<case>\sessions.json
for %%I in ("%SESSIONS%") do set "CASE_DIR=%%~dpI"
for %%I in ("%CASE_DIR:~0,-1%") do set "INPUTS_DIR=%%~dpI"
for %%I in ("%INPUTS_DIR:~0,-1%") do set "TASK_ROOT=%%~dpI"
set "DRIVER=%TASK_ROOT%driver\driver.py"

set "APP_PORT=3001"

rem === Start the service (reference). CANDIDATES: replace with your server. ===
start "ref-server" /b python "%HERE%server.py"

python -c "import socket,sys,time;port=int('%APP_PORT%');d=time.time()+10;ok=False" 2>nul
ping -n 2 127.0.0.1 >nul

python "%DRIVER%" --sessions "%SESSIONS%" --output-dir "%OUTDIR%" --port %APP_PORT%
set "RC=%ERRORLEVEL%"
taskkill /f /fi "WINDOWTITLE eq ref-server" >nul 2>&1
exit /b %RC%
