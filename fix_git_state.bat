@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Clear the interrupted pull (keeps all your current files) ===
git merge --quit
echo.
git status --short | findstr /v "outputs/cache data/processed" 
echo.
echo Done. Your files were not changed. Now run start_auto_push.bat
pause
