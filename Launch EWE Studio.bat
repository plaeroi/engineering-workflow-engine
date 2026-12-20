@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"
set "STATE_DIR=%LOCALAPPDATA%\ewe-studio"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"

call "%~dp0Stop EWE Studio.bat" >nul 2>nul

where uv >nul 2>nul
if errorlevel 1 (
    echo [ERROR] 'uv' was not found on PATH. Install uv or activate your Python environment.
    pause
    exit /b 1
)

uv run --offline python -c "import ewe, fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] EWE Studio dependencies ^(fastapi, uvicorn^) are not installed.
    echo Run: uv sync --extra studio
    pause
    exit /b 1
)

if not exist "src\ewe\studio\static\index.html" (
    echo [INFO] Built Studio bundle not found in src\ewe\studio\static. Building now...
    where npm >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] npm is required to build the Studio frontend bundle.
        pause
        exit /b 1
    )
    pushd studio
    call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    popd
)

powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 8420 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { $proc = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess) -ErrorAction SilentlyContinue; if ($proc -and $proc.CommandLine -match 'ewe' -and $proc.CommandLine -match 'studio') { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 400 } elseif ($proc) { Write-Error ('Port 8420 is in use by unrelated process ' + $proc.Name + ' (PID ' + $proc.ProcessId + ')'); exit 1 } }"
if errorlevel 1 (
    echo [ERROR] Port 8420 is occupied by another application. Stop it or use a different port.
    pause
    exit /b 1
)

for /f "usebackq delims=" %%T in (`uv run --offline python -c "import secrets; print(secrets.token_urlsafe(24))"`) do set "EWE_STUDIO_TOKEN=%%T"
if "%EWE_STUDIO_TOKEN%"=="" (
    echo [ERROR] Failed to generate session token.
    pause
    exit /b 1
)
> "%STATE_DIR%\session.token" echo %EWE_STUDIO_TOKEN%

set "PY_EXE=%CD%\.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=uv"

echo Starting EWE Studio on http://127.0.0.1:8420 ...
if exist "%CD%\.venv\Scripts\python.exe" (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$p = Start-Process -FilePath '%PY_EXE%' -ArgumentList '-m','ewe.cli.main','studio','--host','127.0.0.1','--port','8420','--no-browser' -WorkingDirectory '%CD%' -PassThru -WindowStyle Minimized; $p.Id"`) do set "EWE_PID=%%P"
) else (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$p = Start-Process -FilePath 'uv' -ArgumentList 'run','--offline','ewe','studio','--host','127.0.0.1','--port','8420','--no-browser' -WorkingDirectory '%CD%' -PassThru -WindowStyle Minimized; $p.Id"`) do set "EWE_PID=%%P"
)

if "%EWE_PID%"=="" (
    echo [ERROR] Failed to launch EWE Studio backend process.
    pause
    exit /b 1
)

echo %EWE_PID%> "%STATE_DIR%\studio-backend.pid"

powershell -NoProfile -Command "$procId = %EWE_PID%; $deadline = (Get-Date).AddSeconds(25); $ok = $false; while ((Get-Date) -lt $deadline) { if (-not (Get-Process -Id $procId -ErrorAction SilentlyContinue)) { exit 2 }; try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8420/api/health' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}; Start-Sleep -Milliseconds 350 }; if (-not $ok) { exit 1 }"
if errorlevel 1 (
    echo [ERROR] EWE Studio backend exited or did not become ready on 127.0.0.1:8420.
    call "%~dp0Stop EWE Studio.bat"
    pause
    exit /b 1
)

start "" "http://127.0.0.1:8420/"
echo EWE Studio is running ^(PID %EWE_PID%^).
echo Session token saved to: %STATE_DIR%\session.token
echo Use "Stop EWE Studio.bat" to shut down.
endlocal
