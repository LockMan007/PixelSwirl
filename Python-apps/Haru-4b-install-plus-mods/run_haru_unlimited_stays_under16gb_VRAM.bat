@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
set HF_HOME=%cd%\models
set HF_HUB_CACHE=%cd%\models\hub
cd haru
start "" http://localhost:8998
python ..\launch_unlimited.py --hf-repo higurashi-ai/Haru-4B --codec-backend triton --network-profile local --warmup-frames 16 --time-limit 31536000
pause
