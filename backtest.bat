@echo off
title Plumbline backtest
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -m engine.backtest %* && start "" reports\backtest_report.html
pause
