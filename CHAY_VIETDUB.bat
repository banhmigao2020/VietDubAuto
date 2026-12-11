@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Chay VietDubAuto ban moi: theo doi Video goc, 2. Da dich; mo trang trang thai tren trinh duyet.
rem Cua so nay phai de yen, dong lai la tat VietDubAuto (lan mo sau lam tiep tu cho da luu).
call "%~dp0TIM_PYTHON.bat"
if not defined PY (
  echo Chua co moi truong Python. Chay CAI_DAT.bat truoc, hoac sua dong VENV_CU trong TIM_PYTHON.bat.
  pause
  exit /b 1
)
"%PY%" -m vietdub.app --config config.yaml
pause
