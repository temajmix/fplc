@echo off
cd /d A:\FPLC
set PYTHON=C:\Users\artem\AppData\Local\Microsoft\WindowsApps\python.exe
"%PYTHON%" -u -m src.telegram --run
