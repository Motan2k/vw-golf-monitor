@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul || (echo Python nu este instalat. Instaleaza-l de pe python.org & pause & exit /b 1)
python -c "import serial" 2>nul || (echo Instalez pyserial (necesar doar pentru ELM327)... & python -m pip install --quiet pyserial)
echo Pornesc monitorul motor pe http://localhost:8765 ...
python server.py
pause
