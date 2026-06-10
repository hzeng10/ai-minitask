@echo off
rem Solution wrapper template (Windows).
rem The runner invokes this with:  run.cmd --sessions <sessions.json> --output-dir <dir>
rem In most cases you only need to change the ONE line marked "START YOUR SERVICE".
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

rem Locate the provided grading client: <SESSIONS> = ...\inputs\<case>\sessions.json
for %%I in ("%SESSIONS%") do set "CASE_DIR=%%~dpI"
for %%I in ("%CASE_DIR:~0,-1%") do set "INPUTS_DIR=%%~dpI"
for %%I in ("%INPUTS_DIR:~0,-1%") do set "TASK_ROOT=%%~dpI"
set "DRIVER=%TASK_ROOT%driver\driver.py"

set "APP_PORT=3001"

rem === START YOUR SERVICE (replace this line with however you launch yours) ========
start "my-service" /b cmd /c "%HERE%server-stub.cmd"
rem =================================================================================

ping -n 3 127.0.0.1 >nul

python "%DRIVER%" --sessions "%SESSIONS%" --output-dir "%OUTDIR%" --port %APP_PORT%
set "RC=%ERRORLEVEL%"
taskkill /f /fi "WINDOWTITLE eq my-service" >nul 2>&1
exit /b %RC%
