@echo off
rem Dispatch by %RUNNER% (default: python) to the appropriate language runner.
rem
rem Usage: scripts\run-all.cmd <task-id> <solution-dir> [extra runner args...]
rem Env:   RUNNER=python|go|java|cpp|rust  (default: python)

setlocal enabledelayedexpansion

if "%~1"=="" (
  echo usage: run-all.cmd ^<task-id^> ^<solution-dir^> [runner-args...] 1>&2
  exit /b 2
)
if "%~2"=="" (
  echo usage: run-all.cmd ^<task-id^> ^<solution-dir^> [runner-args...] 1>&2
  exit /b 2
)
set TASK=%~1
set SOLUTION=%~2
shift
shift

set REPO_ROOT=%~dp0..
pushd "%REPO_ROOT%"

if "%RUNNER%"=="" set RUNNER=python

set ARGS=
:collect
if "%~1"=="" goto :run
set ARGS=%ARGS% "%~1"
shift
goto :collect

:run
if /i "%RUNNER%"=="python" (
  python runners\python\runner.py --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)
if /i "%RUNNER%"=="python3" (
  python runners\python\runner.py --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)
if /i "%RUNNER%"=="go" (
  if not exist runners\go\runner.exe (
    echo [run-all] building Go runner... 1>&2
    pushd runners\go && go build -o runner.exe .\... && popd
  )
  runners\go\runner.exe --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)
if /i "%RUNNER%"=="java" (
  if not exist runners\java\runner.jar (
    echo [run-all] building Java runner... 1>&2
    pushd runners\java && call build.cmd && popd
  )
  java -jar runners\java\runner.jar --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)
if /i "%RUNNER%"=="cpp" (
  if not exist runners\cpp\runner.exe (
    echo [run-all] building C++ runner... 1>&2
    pushd runners\cpp && call build.cmd && popd
  )
  runners\cpp\runner.exe --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)
if /i "%RUNNER%"=="rust" (
  if not exist runners\rust\target\release\runner.exe (
    echo [run-all] building Rust runner... 1>&2
    pushd runners\rust && cargo build --release && popd
  )
  runners\rust\target\release\runner.exe --solution "%SOLUTION%" --task "%TASK%" %ARGS%
  goto :end
)

echo error: unknown RUNNER=%RUNNER% (expected python^|go^|java^|cpp^|rust) 1>&2
popd
exit /b 2

:end
set EC=%ERRORLEVEL%
popd
exit /b %EC%
