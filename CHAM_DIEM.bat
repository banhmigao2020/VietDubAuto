@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Cham diem nguoi noi: keo tha 2 file Excel (ban AI dich + ban fen da soat) vao file nay.
call "%~dp0TIM_PYTHON.bat"
if not defined PY (
  echo Chua co moi truong Python. Chay CAI_DAT.bat truoc.
  pause
  exit /b 1
)
if "%~2"=="" (
  echo Keo tha CA HAI file Excel vao CHAM_DIEM.bat: ban AI dich va ban da soat.
  pause
  exit /b 1
)
"%PY%" -m tools.cham_diem %*
echo.
pause
