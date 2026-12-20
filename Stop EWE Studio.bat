@echo off
setlocal enabledelayedexpansion

set "STATE_DIR=%LOCALAPPDATA%\ewe-studio"
set "STOPPED=0"

for %%F in ("%STATE_DIR%\studio-backend.pid" "%STATE_DIR%\studio-frontend.pid") do (
    if exist "%%~F" (
        set /p TARGET_PID=<"%%~F"
        if not "!TARGET_PID!"=="" (
            taskkill /PID !TARGET_PID! /T /F >nul 2>nul
            if not errorlevel 1 (
                echo Stopped EWE Studio process PID !TARGET_PID!.
                set "STOPPED=1"
            )
        )
        del /f /q "%%~F" >nul 2>nul
    )
)

powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 8420 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { $proc = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess) -ErrorAction SilentlyContinue; if ($proc -and $proc.CommandLine -match 'ewe' -and $proc.CommandLine -match 'studio') { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue; exit 10 } }"
if "%ERRORLEVEL%"=="10" set "STOPPED=1"

if exist "%STATE_DIR%\session.token" del /f /q "%STATE_DIR%\session.token" >nul 2>nul

if "%STOPPED%"=="0" (
    echo No tracked EWE Studio processes found in %STATE_DIR%.
)
endlocal
