@echo off
setlocal EnableExtensions DisableDelayedExpansion
echo Checking KrystallizeD Audio. The desktop test opens a window briefly.
set "LOG=%~dp0..\verification.log"
echo See "%LOG%" for details.
set "LONG_TEST="
if /i "%~1"=="--long" set "LONG_TEST=--long"
call "%~dp0run.bat" --verify %LONG_TEST% > "%LOG%" 2>&1
set "RESULT=%ERRORLEVEL%"
if defined CI type "%LOG%"
if "%RESULT%"=="0" (
    echo Verification passed.
) else (
    echo Verification failed. Open "%LOG%" for details.
)
if not defined CI pause
exit /b %RESULT%
