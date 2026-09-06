@echo off
setlocal enabledelayedexpansion

title HOLYCOW INDEX 2.0 - Windows Uninstaller
cls
echo =========================================================================
echo    🐮 HOLYCOW INDEX 2.0 - Windows Uninstaller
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

echo [ERROR] Python not found.
pause
exit /b 1

:PYTHON_FOUND
echo Are you sure you want to uninstall HOLYCOW INDEX 2.0?
echo [1] Uninstall software (Keep scraped catalogs and database data)
echo [2] Complete Purge (Delete EVERYTHING including catalogs and database)
echo [3] Cancel
echo.
set /p "CHOICE=Select an option [1-3]: "

if "%CHOICE%"=="1" (
    %PY_CMD% setup_holycow.py uninstall
) else if "%CHOICE%"=="2" (
    %PY_CMD% setup_holycow.py uninstall --purge-data
) else (
    echo Uninstallation cancelled.
)

echo.
pause
