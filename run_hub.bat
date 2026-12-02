@echo off
setlocal
cd /d "%~dp0"
if "%SYSGUARD_ADMIN_PASSWORD%"=="" (
  echo SYSGUARD_ADMIN_PASSWORD is required. Set it in this terminal before running this file.
  pause
  exit /b 1
)
if "%SYSGUARD_ENROLLMENT_TOKEN%"=="" (
  echo SYSGUARD_ENROLLMENT_TOKEN is required. Set it in this terminal before running this file.
  pause
  exit /b 1
)
set SYSGUARD_BIND_HOST=0.0.0.0
call .venv\Scripts\activate.bat
python -m uvicorn app.main:app --host 0.0.0.0 --port 8765
endlocal
