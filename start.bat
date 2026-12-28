@echo off
title Plumbline
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up. This takes a few minutes.
  py -3.12 -m venv .venv || goto :bad
  .venv\Scripts\python -m pip install -q -r requirements.txt || goto :bad
)
if not exist "web\dist\index.html" (
  pushd web
  call npm ci || (popd & goto :bad)
  call npm run build || (popd & goto :bad)
  popd
)
if not "%1"=="--no-browser" start "" /min cmd /c "timeout /t 6 >nul & start http://localhost:8765"
:run
.venv\Scripts\python -m server
if %errorlevel%==3 (timeout /t 5 >nul & exit /b)
echo.
echo Plumbline stopped. Restarting in 10 seconds. Close this window to stop it for good.
timeout /t 10 >nul
goto :run
:bad
echo.
echo Setup failed. The message above says why.
pause
