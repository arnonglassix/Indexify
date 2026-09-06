@echo off
setlocal enabledelayedexpansion

title HOLYCOW INDEX 2.0 - Windows Installer
cls
echo =========================================================================
echo    🐮 HOLYCOW INDEX 2.0 - Automated Windows Installer
echo =========================================================================
echo.

cd /d "%~dp0"

REM Find Python 3
where py >nul 2>nul
if %errorlevel% equ 0 (
    set "PY_CMD=py -3.12"
    goto :PYTHON_FOUND
)

where python >nul 2>nul
if %errorlevel% equ 0 (
    set "PY_CMD=python"
    goto :PYTHON_FOUND
)

echo [ERROR] Python 3.10+ was not found on your system!
echo Please install Python from https://www.python.org/downloads/ and ensure "Add Python to PATH" is checked.
echo.
pause
exit /b 1

:PYTHON_FOUND
echo [*] Using Python interpreter: %PY_CMD%
echo.

%PY_CMD% setup_holycow.py install

if %errorlevel% equ 0 (
    echo.
    echo =========================================================================
    echo   Installation Finished!
    echo   You can now launch the app anytime via: start_holycow.bat
    echo =========================================================================
    echo.
) else (
    echo.
    echo [ERROR] Installation encountered an error.
    echo.
)

pause
