@echo off
cd /d "%~dp0"
if exist "%~dp0MangaWorkbench.exe" (
  start "" "%~dp0MangaWorkbench.exe" workbench
  exit /b
)
if exist "%~dp0dist\MangaWorkbench\MangaWorkbench.exe" (
  start "" "%~dp0dist\MangaWorkbench\MangaWorkbench.exe" workbench
  exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0launcher.pyw" workbench
  exit /b
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0launcher.pyw" workbench
  exit /b
)
echo Python 3.10+ is required. See README.md for setup.
pause
