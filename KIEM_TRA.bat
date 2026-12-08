@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Kiem tra may + do toc do tung buoc. Keo tha 1 video vao file nay de chay luot 1 tren video do.
rem Neu thu muc nay chua co .venv thi dung tam moi truong Python cua ban VietDub cu (khong sua gi ban cu).
set "VENV_CU=D:\VIETDUB\VietDubAuto\.venv"
set "PY="
if defined VIETDUB_PY set "PY=%VIETDUB_PY%"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "%VENV_CU%\Scripts\python.exe" set "PY=%VENV_CU%\Scripts\python.exe"
if not defined PY (
  echo Chua co moi truong Python. Chay CAI_DAT.bat truoc, hoac sua dong VENV_CU trong file nay.
  pause
  exit /b 1
)
echo Dung Python: %PY%
"%PY%" -m tools.kiem_tra %*
echo.
pause
