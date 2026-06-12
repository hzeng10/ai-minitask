@echo off
rem Solution wrapper template (Windows).
rem The runner invokes this with:  run.cmd --conversations <conversations.json> --output-dir <dir>
rem In most cases you only need to change the ONE line marked "START YOUR SERVICE".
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

rem Locate the provided grading client: <CONVERSATIONS> = ...\inputs\<case>\conversations.json
for %%I in ("%CONVERSATIONS%") do set "CASE_DIR=%%~dpI"
for %%I in ("%CASE_DIR:~0,-1%") do set "INPUTS_DIR=%%~dpI"
for %%I in ("%INPUTS_DIR:~0,-1%") do set "TASK_ROOT=%%~dpI"
set "DRIVER=%TASK_ROOT%driver\driver.py"

rem Your service spawns the mock upstream agents from here (see problem.md §4/§5):
set "MOCK_AGENT_DIR=%TASK_ROOT%agents"
if not defined PYTHON set "PYTHON=python"

rem --- pick a FREE port and expose it to your service (never hardcode 3001: it would
rem     collide with a stale service from a previous run) ---
for /f %%P in ('%PYTHON% -c "import socket;s=socket.socket();s.bind((\"127.0.0.1\",0));print(s.getsockname()[1]);s.close()"') do set "APP_PORT=%%P"
if not defined APP_PORT set "APP_PORT=3001"

rem === START YOUR SERVICE (replace this line with however you launch yours) ========
start "my-service" /b cmd /c "%HERE%server-stub.cmd"
rem =================================================================================

ping -n 3 127.0.0.1 >nul

%PYTHON% "%DRIVER%" --conversations "%CONVERSATIONS%" --output-dir "%OUTDIR%" --port %APP_PORT%
set "RC=%ERRORLEVEL%"

rem --- stop your service by killing whoever listens on our (unique) port. This both
rem     cleans up and releases the runner's stdout pipe before we exit ---
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":%APP_PORT% " ^| findstr LISTENING') do taskkill /f /pid %%P >nul 2>&1
exit /b %RC%
