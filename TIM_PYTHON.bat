@echo off
rem Tim moi truong Python de chay VietDubAuto -> dat bien PY (rong neu khong co).
rem Dung trong file .bat khac:  call "%~dp0TIM_PYTHON.bat"
rem Thu lan luot: VIETDUB_PY (neu dat), .venv trong thu muc nay, moi truong cua ban VietDub cu (VENV_CU).
rem CHI chon moi truong CO DU thu vien (flask, rapidocr...). Moi truong trong / thieu (vd do THU_MODEL.bat cu
rem tu tao) se bi bo qua. Neu khong cai nao du thi dung tam cai dau tien tim thay va canh bao.
if not defined VENV_CU set "VENV_CU=D:\VIETDUB\VietDubAuto\.venv"
set "PY="
set "PY_THIEU="
if defined VIETDUB_PY call :thu "%VIETDUB_PY%"
if not defined PY call :thu "%~dp0.venv\Scripts\python.exe"
if not defined PY call :thu "%VENV_CU%\Scripts\python.exe"
if not defined PY if defined PY_THIEU (
  echo CANH BAO: moi truong Python "%PY_THIEU%" thieu thu vien. Chay CAI_DAT.bat de cai lai.
  set "PY=%PY_THIEU%"
)
exit /b 0

:thu
if not exist "%~1" exit /b 0
"%~1" -c "import flask, yaml, openpyxl, rapidocr_onnxruntime" >nul 2>nul && (set "PY=%~1" & exit /b 0)
if not defined PY_THIEU set "PY_THIEU=%~1"
exit /b 0
