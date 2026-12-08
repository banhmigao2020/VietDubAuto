@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Cai dat VietDubAuto (day du) ===
where python >nul 2>nul || (echo Chua co Python 3.10-3.13. Cai Python roi chay lai. & pause & exit /b 1)
where ffmpeg >nul 2>nul || echo CANH BAO: chua thay ffmpeg trong PATH. Cai FFmpeg hoac sua duong dan trong config.yaml.
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || goto :loi
echo.
echo --- Cai mo hinh AI (nang, mat vai phut) ---
pip install -r requirements-ai.txt --extra-index-url https://pnnbao97.github.io/llama-cpp-python-v0.3.16/cpu/ || goto :loi
echo.
echo Con 2 viec lam tay:
echo   1) Cai Ollama (ollama.com) roi chay:  ollama pull qwen3:8b
echo   2) Cai eSpeak NG (cho VieNeu) neu VieNeu bao thieu; dat giong cua ban vao  Giong mau\giong.wav
echo Xong. Chay MO_VIETDUB_AUTO.bat de bat dau.
pause
exit /b 0
:loi
echo Cai dat bi loi, xem thong bao phia tren.
pause
exit /b 1
