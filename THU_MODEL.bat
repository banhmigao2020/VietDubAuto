@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Thu chon model Groq (VietDubAuto) ===
rem Dung chung moi truong Python voi VietDub - KHONG tu tao .venv moi nua (truoc day tao .venv trong, lam
rem CHAY_VIETDUB.bat chon nham va bao "No module named 'flask'").
call "%~dp0TIM_PYTHON.bat"
if not defined PY (
  echo Chua co moi truong Python. Chay CAI_DAT.bat truoc.
  pause
  exit /b 1
)
"%PY%" -m tools.thu_model %*
echo.
pause
