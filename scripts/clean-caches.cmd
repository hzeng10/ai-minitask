@echo off
rem Remove suspicious cache artifacts from inputs/ directories on Windows.
setlocal
set REPO_ROOT=%~dp0..

for /r "%REPO_ROOT%\tasks" %%f in (*.cache) do (
  echo deleting %%f
  del /q "%%f" 2>nul
)
for /r "%REPO_ROOT%\tasks" %%f in (*.dxf2png-cache-v2) do (
  echo deleting %%f
  del /q "%%f" 2>nul
)
for /d /r "%REPO_ROOT%\tasks" %%d in (__pycache__) do (
  echo removing %%d
  rmdir /s /q "%%d" 2>nul
)
echo [clean-caches] done.
endlocal
