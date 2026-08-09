@echo off
cd /d "C:\Users\QIU\Desktop\arena_detector"
set "PYTHON_EXE=C:\Users\QIU\AppData\Local\Programs\Python\Python313\python.exe"
set "STDOUT_LOG=C:\Users\QIU\Desktop\arena_detector\arena_app_stdout.log"

if not exist "%PYTHON_EXE%" (
    echo Python executable not found:
    echo %PYTHON_EXE%
    pause
    exit /b 1
)

echo.>> "%STDOUT_LOG%"
echo ==== Arena Detector started %date% %time% ====>> "%STDOUT_LOG%"
"%PYTHON_EXE%" arena_app.py >> "%STDOUT_LOG%" 2>&1
pause
