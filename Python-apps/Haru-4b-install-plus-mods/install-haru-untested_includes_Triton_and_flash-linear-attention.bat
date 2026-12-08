@echo off
setlocal
cd /d "%~dp0"

set "P1=https://"
set "P2=download."
set "P3=pytorch.org/whl/cu128"
set "G1=https://"
set "G2=github.com"
set "G3=/higurashi-ai/Haru.git"

if not exist "haru\pyproject.toml" (
    echo Cloning Haru repository into current folder...
    git clone "%G1%%G2%%G3%" temp_haru
    xcopy /E /I /Y temp_haru\* .
    xcopy /E /I /Y /H temp_haru\.git .git\
    rmdir /S /Q temp_haru
)

if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)
call .venv\Scripts\activate.bat

echo Updating pip...
python -m pip install --upgrade pip

echo Installing Haru package...
pip install -e ./haru

echo Replacing PyTorch with CUDA 12.8 build...
python -m pip uninstall -y torch torchvision torchaudio
python -m pip install torch torchvision torchaudio --index-url "%P1%%P2%%P3%"

echo Installing Triton and Flash Linear Attention for real-time speed...
python -m pip install -U triton-windows
python -m pip install -U flash-linear-attention

set HF_HOME=%cd%\models
set HF_HUB_CACHE=%cd%\models\hub

(
echo @echo off
echo cd /d "%%~dp0"
echo call .venv\Scripts\activate.bat
echo set HF_HOME=%%cd%%\models
echo set HF_HUB_CACHE=%%cd%%\models\hub
echo cd haru
echo start "" http://localhost:8998
echo python -m haru.server --hf-repo higurashi-ai/Haru-4B --codec-backend triton --network-profile local --warmup-frames 16
echo pause
) > run_haru.bat

echo Verifying GPU support...
python -c "import torch; print('CUDA Available:', torch.cuda.is_available()); print('Device:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'None')"

echo Starting Haru-4B...
cd haru
start "" http://localhost:8998
python -m haru.server --hf-repo higurashi-ai/Haru-4B --codec-backend triton --network-profile local --warmup-frames 16

pause
