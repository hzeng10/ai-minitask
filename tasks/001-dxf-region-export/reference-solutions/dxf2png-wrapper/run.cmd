@echo off
rem Shim: activate the dxf2png venv and exec the CLI with whatever args runner injected.

if "%DXF2PNG_VENV%"=="" set DXF2PNG_VENV=C:\dev\dxf2png\.venv
if not exist "%DXF2PNG_VENV%\Scripts\activate.bat" (
  echo error: dxf2png venv not found at %DXF2PNG_VENV%\Scripts\activate.bat 1>&2
  echo        set DXF2PNG_VENV env var to override, or install dxf2png. 1>&2
  exit /b 2
)

call "%DXF2PNG_VENV%\Scripts\activate.bat"
dxf2png %*
exit /b %ERRORLEVEL%
