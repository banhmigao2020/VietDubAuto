@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Thu chon model Groq (VietDubAuto) ===
if not exist .venv\Scripts\python.exe (
  echo Lan dau chay: tao moi truong Python rieng cho thu muc nay...
  python -m venv .venv || (echo Khong tao duoc moi truong Python. Kiem tra Python da cai chua. & pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -c "import yaml, openpyxl" 2>nul || pip install -q pyyaml openpyxl || (echo Cai thu vien bi loi, xem thong bao phia tren. & pause & exit /b 1)
python -m tools.thu_model %*
echo.
pause
