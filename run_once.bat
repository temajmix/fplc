@echo off
setlocal
cd /d A:\FPLC
set PYTHON=C:\Users\artem\AppData\Local\Microsoft\WindowsApps\python.exe
"%PYTHON%" -m src.crawl --all >> data\crawl.log 2>&1
"%PYTHON%" -m src.alerts --check >> data\alerts.log 2>&1
"%PYTHON%" -m src.items --persist >> data\items.log 2>&1
"%PYTHON%" -m src.insights >> data\insights.log 2>&1
"%PYTHON%" -m src.report >> data\report.log 2>&1
"%PYTHON%" -m src.digest >> data\digest.log 2>&1
"%PYTHON%" -m src.dashboard >> data\dashboard.log 2>&1
endlocal
