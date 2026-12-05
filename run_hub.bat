@echo off
setlocal
cd /d "%~dp0"
if "%SYSGUARD_ADMIN_PASSWORD%"=="" (
  echo [ERROR] SYSGUARD_ADMIN_PASSWORD is required.
  echo Set it in the parent PowerShell session before running this file.
  goto :error
)
if "%SYSGUARD_ENROLLMENT_TOKEN%"=="" (
  echo [ERROR] SYSGUARD_ENROLLMENT_TOKEN is required.
  echo Set it in the parent PowerShell session before running this file.
  goto :error
)
where py >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Install Python 3.10 or newer before starting the hub.
  goto :error
)
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo [ERROR] Python 3.10 or newer is required.
  goto :error
)
if not exist .venv\Scripts\python.exe (
  echo Creating the SysGuard Python environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)
echo Checking SysGuard dependencies...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :error
set SYSGUARD_BIND_HOST=0.0.0.0
echo Starting SysGuard LAN hub on port 8765...
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8765
if errorlevel 1 goto :error
goto :end
:error
echo.
echo The LAN hub could not start. Check the messages above.
pause
:end
endlocal
