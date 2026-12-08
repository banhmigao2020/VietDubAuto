@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
echo Dang mo giao dien web VietDubAuto...
echo (Cua so nay phai de yen, dong lai la tat giao dien)
python -m vietdub.main web
pause
