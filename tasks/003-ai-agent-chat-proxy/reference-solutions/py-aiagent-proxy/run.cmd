@echo off
rem Wrapper (Windows): start the reference chat-proxy, then run the task-provided grading driver.
setlocal enabledelayedexpansion
set "HERE=%~dp0"

set "CONVERSATIONS="
set "OUTDIR="
:parse
if "%~1"=="" goto endparse
if /I "%~1"=="--conversations" (set "CONVERSATIONS=%~2" & shift & shift & goto parse)
if /I "%~1"=="--output-dir"    (set "OUTDIR=%~2"        & shift & shift & goto parse)
shift
goto parse
:endparse

for %%I in ("%CONVERSATIONS%") do set "CASE_DIR=%%~dpI"
for %%I in ("%CASE_DIR:~0,-1%") do set "INPUTS_DIR=%%~dpI"
for %%I in ("%INPUTS_DIR:~0,-1%") do set "TASK_ROOT=%%~dpI"
set "DRIVER=%TASK_ROOT%driver\driver.py"

set "MOCK_AGENT_DIR=%TASK_ROOT%agents"
if not defined PYTHON set "PYTHON=python"

rem --- pick a FREE port (never hardcode: avoids colliding with a stale service) ---
for /f %%P in ('%PYTHON% -c "import socket;s=socket.socket();s.bind((\"127.0.0.1\",0));print(s.getsockname()[1]);s.close()"') do set "APP_PORT=%%P"
if not defined APP_PORT set "APP_PORT=3001"

rem === Start the reference service in the background. ===
start "ref-proxy" /b "%PYTHON%" "%HERE%server.py"

rem --- brief wait before handing off (the driver itself also polls /health) ---
ping -n 3 127.0.0.1 >nul

%PYTHON% "%DRIVER%" --conversations "%CONVERSATIONS%" --output-dir "%OUTDIR%" --port %APP_PORT%
set "RC=%ERRORLEVEL%"

rem --- stop the service by killing whoever listens on our (unique) port: releases the
rem     runner's stdout pipe before we exit, and leaves no orphan ---
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":%APP_PORT% " ^| findstr LISTENING') do taskkill /f /pid %%P >nul 2>&1
exit /b %RC%
