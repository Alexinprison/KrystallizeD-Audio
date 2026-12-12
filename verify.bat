@echo off
setlocal EnableExtensions DisableDelayedExpansion
echo Checking KrystallizeD Audio. The desktop test opens a window briefly.
echo See verification.log in this folder for details.
set "LONG_TEST="
if /i "%~1"=="--long" set "LONG_TEST=--long"
call "%~dp0run.bat" --verify %LONG_TEST% > "%~dp0verification.log" 2>&1
set "RESULT=%ERRORLEVEL%"
if defined CI type "%~dp0verification.log"
if "%RESULT%"=="0" (
    echo Verification passed.
) else (
    echo Verification failed. Open verification.log in this folder for details.
)
if not defined CI pause
exit /b %RESULT%
