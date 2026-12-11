@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Kiem tra may + do toc do tung buoc. Keo tha 1 video vao file nay de chay luot 1 tren video do.
call "%~dp0TIM_PYTHON.bat"
if not defined PY (
  echo Chua co moi truong Python. Chay CAI_DAT.bat truoc, hoac sua dong VENV_CU trong TIM_PYTHON.bat.
  pause
  exit /b 1
)
echo Dung Python: %PY%
"%PY%" -m tools.kiem_tra %*
echo.
pause
