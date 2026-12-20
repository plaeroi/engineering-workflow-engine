@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"
set "STATE_DIR=%LOCALAPPDATA%\ewe-studio"
if not exist "%STATE_DIR%" mkdir "%STATE_DIR%"

call "%~dp0Stop EWE Studio.bat" >nul 2>nul

where uv >nul 2>nul
if errorlevel 1 (
    echo [ERROR] 'uv' was not found on PATH.
    pause
    exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] 'npm' was not found on PATH. Node.js 20+ is required for Dev mode.
    pause
    exit /b 1
)

uv run --offline python -c "import ewe, fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] EWE Studio Python dependencies are not installed. Run: uv sync --dev
    pause
    exit /b 1
)

if not exist "studio\node_modules" (
    echo [ERROR] studio\node_modules not found. Run: cd studio ^&^& npm install
    pause
    exit /b 1
)

powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 8420 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { $proc = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess) -ErrorAction SilentlyContinue; if ($proc -and $proc.CommandLine -match 'ewe' -and $proc.CommandLine -match 'studio') { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 400 } elseif ($proc) { Write-Error ('Port 8420 is in use by unrelated process ' + $proc.Name); exit 1 } }"
if errorlevel 1 (
    echo [ERROR] Port 8420 is occupied by another application.
    pause
    exit /b 1
)

for /f "usebackq delims=" %%T in (`uv run --offline python -c "import secrets; print(secrets.token_urlsafe(24))"`) do set "EWE_STUDIO_TOKEN=%%T"
> "%STATE_DIR%\session.token" echo %EWE_STUDIO_TOKEN%

echo Starting EWE Studio Backend ^(127.0.0.1:8420^)...
if exist "%CD%\.venv\Scripts\python.exe" (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$p = Start-Process -FilePath '%CD%\.venv\Scripts\python.exe' -ArgumentList '-m','ewe.cli.main','studio','--host','127.0.0.1','--port','8420','--no-browser' -WorkingDirectory '%CD%' -PassThru -WindowStyle Minimized; $p.Id"`) do set "BACK_PID=%%P"
) else (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$p = Start-Process -FilePath 'uv' -ArgumentList 'run','--offline','ewe','studio','--host','127.0.0.1','--port','8420','--no-browser' -WorkingDirectory '%CD%' -PassThru -WindowStyle Minimized; $p.Id"`) do set "BACK_PID=%%P"
)
echo %BACK_PID%> "%STATE_DIR%\studio-backend.pid"

powershell -NoProfile -Command "$procId = %BACK_PID%; $deadline = (Get-Date).AddSeconds(25); $ok = $false; while ((Get-Date) -lt $deadline) { if (-not (Get-Process -Id $procId -ErrorAction SilentlyContinue)) { exit 2 }; try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8420/api/health' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}; Start-Sleep -Milliseconds 350 }; if (-not $ok) { exit 1 }"
if errorlevel 1 (
    echo [ERROR] Backend exited or failed readiness check.
    call "%~dp0Stop EWE Studio.bat"
    pause
    exit /b 1
)

echo Starting Vite Dev Server ^(127.0.0.1:5173^)...
for /f "usebackq delims=" %%F in (`powershell -NoProfile -Command "$p = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','npm run dev -- --host 127.0.0.1 --port 5173' -WorkingDirectory '%CD%\studio' -PassThru -WindowStyle Minimized; $p.Id"`) do set "FRONT_PID=%%F"
echo %FRONT_PID%> "%STATE_DIR%\studio-frontend.pid"

powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(20); $ok = $false; while ((Get-Date) -lt $deadline) { try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}; Start-Sleep -Milliseconds 350 }; if (-not $ok) { exit 1 }"

start "" "http://127.0.0.1:5173/"
echo EWE Studio Dev running ^(Backend PID %BACK_PID%, Vite PID %FRONT_PID%^).
echo Session token saved to: %STATE_DIR%\session.token
endlocal
