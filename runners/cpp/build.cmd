@echo off
rem Build the C++ runner on Windows.
rem Tries MSVC's cl.exe first (requires "x64 Native Tools Command Prompt"),
rem then falls back to MinGW g++.
setlocal
cd /d "%~dp0"

where cl >nul 2>nul
if not errorlevel 1 (
  echo Using MSVC...
  cl /std:c++17 /EHsc /O2 /Fe:runner.exe runner.cpp
  exit /b %ERRORLEVEL%
)

where g++ >nul 2>nul
if not errorlevel 1 (
  echo Using MinGW g++...
  g++ -std=c++17 -O2 -static-libgcc -static-libstdc++ runner.cpp -o runner.exe
  exit /b %ERRORLEVEL%
)

echo error: neither cl.exe nor g++ found in PATH. 1>&2
echo Open "x64 Native Tools Command Prompt for VS" or install MinGW. 1>&2
exit /b 2
endlocal
