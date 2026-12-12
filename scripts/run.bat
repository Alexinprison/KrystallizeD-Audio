@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
if exist "%ROOT%\runtime\python.exe" goto portable
pushd "%ROOT%" || exit /b 1
set "ENV_PY=.venv\Scripts\python.exe"
if exist "%ENV_PY%" goto check
py -3 -c "import sys,tkinter; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
    if errorlevel 1 goto fail
    goto check
)
python -c "import sys,tkinter; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.10 or newer from python.org with Tcl/Tk and pip enabled.
    goto fail
)
python -m venv .venv
if errorlevel 1 goto fail
:check
"%ENV_PY%" -c "import sys,tkinter; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 (
    echo Invalid virtual environment. Check Python with Tk or rename .venv to rebuild.
    goto fail
)
"%ENV_PY%" -c "import sys,numpy,PySide6.QtWidgets,cv2,imageio_ffmpeg,onnxruntime,importlib.util; from PIL import ImageTk; sys.exit(importlib.util.find_spec('sounddevice') is None)" >nul 2>&1
if not errorlevel 1 goto ready
echo Installing KrystallizeD Audio dependencies...
"%ENV_PY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto fail
:ready
"%ENV_PY%" "tools\fetch_models.py"
if errorlevel 1 goto fail
popd
set "ENV_PY=%ROOT%\.venv\Scripts\python.exe"
goto start
:portable
set "ENV_PY=%ROOT%\runtime\python.exe"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
for %%F in ("%ROOT%\runtime\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg*.exe") do if not defined KRYSTALLIZED_FFMPEG set "KRYSTALLIZED_FFMPEG=%%~fF"
:start
if /i "%~1"=="--verify" goto verify
"%ENV_PY%" "%~dp0launch.py" %*
if errorlevel 1 goto error
exit /b 0
:verify
set "LONG_TEST="
if /i "%~2"=="--long" set "LONG_TEST=--long"
"%ENV_PY%" "%~dp0verify.py" %LONG_TEST%
if errorlevel 1 goto error
exit /b 0
:fail
popd
:error
echo KrystallizeD Audio could not finish. See the message above and README.md.
if not defined CI if "%~1"=="" pause
exit /b 1
