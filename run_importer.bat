@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "KRYSTALLIZED_SRC=%~dp0"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not exist ".venv\Scripts\python.exe" (
    where python >nul 2>nul || set "PY=py -3"
)
%PY% -c "import tkinter, cv2, numpy, PIL" >nul 2>nul
if errorlevel 1 (
    echo [KrysForge] 正在安装 ZIP 导入器依赖...
    %PY% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [KrysForge] 依赖安装失败。
        pause
        exit /b 1
    )
)
%PY% -m krysforge importer %*
if errorlevel 1 pause
endlocal

