@echo off
rem Build the Java runner. Requires JDK 21.
setlocal
cd /d "%~dp0"

for /f "tokens=2" %%a in ('javac -version 2^>^&1') do set JV=%%a
for /f "delims=. tokens=1" %%a in ("%JV%") do set JM=%%a
if not "%JM%"=="21" (
  echo warning: this runner is tested against JDK 21, found %JM% 1^>^&2
)

if exist build rmdir /s /q build
mkdir build

rem Compile all sources (cmd has no easy `find -print0`, use dir /b /s)
set FILES=
for /r src %%f in (*.java) do call set FILES=%%FILES%% "%%f"
javac --release 21 -d build %FILES%
if errorlevel 1 exit /b 1

rem Package as jar
( echo Main-Class: com.aiminitask.runner.Main
  echo. ) > build\manifest.mf
jar cfm runner.jar build\manifest.mf -C build com
if errorlevel 1 exit /b 1

echo built: %CD%\runner.jar
endlocal
