@echo off
chcp 65001 > nul
cd /d "%~dp0\.."
set PYTHONUTF8=1
python -m traders.online_sim_trader.SimControlUI
pause

