@echo off
chcp 65001 > nul
cd /d "%~dp0\.."
set PYTHONUTF8=1
python -m utils.processing_result.analisys_sim_db
pause

