@echo off
setlocal
cd /d A:\FPLC
set PYTHON=C:\Users\artem\AppData\Local\Microsoft\WindowsApps\python.exe
"%PYTHON%" -m src.site >> data\site.log 2>&1
if errorlevel 1 exit /b 1
cd /d A:\FPLC\site
git add -A
git -c user.name="artem" -c user.email="artem@local" commit -m "Update FPLC site" >> ..\data\site.log 2>&1
git push origin master >> ..\data\site.log 2>&1
endlocal
