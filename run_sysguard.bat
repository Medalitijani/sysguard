@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python launcher was not found.
  echo Install Python 3.10 or newer from https://www.python.org/downloads/
  echo During setup, enable the Python launcher option.
  goto :error
)
if not exist .venv\Scripts\python.exe (
  echo [1/3] Creating the SysGuard Python environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)
echo [2/3] Installing or checking required packages...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :error
echo [3/3] Starting SysGuard...
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
if errorlevel 1 goto :error
goto :end

:error
echo.
echo SysGuard could not start. Read the error above, then try again.
pause
:end
endlocal
