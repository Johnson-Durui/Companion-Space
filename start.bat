@echo off
setlocal
set "PS_ARGS="
:parse_args
if "%~1"=="" goto run_ps
if /i "%~1"=="--online" (set "PS_ARGS=%PS_ARGS% -Mode Online" & goto next_arg)
if /i "%~1"=="--offline" (set "PS_ARGS=%PS_ARGS% -Mode Offline" & goto next_arg)
if /i "%~1"=="--no-local-tts" (set "PS_ARGS=%PS_ARGS% -NoLocalTts" & goto next_arg)
if /i "%~1"=="--mobile" (set "PS_ARGS=%PS_ARGS% -Mobile" & goto next_arg)
if /i "%~1"=="--lan" (set "PS_ARGS=%PS_ARGS% -Lan" & goto next_arg)
if /i "%~1"=="--port" (set "PS_ARGS=%PS_ARGS% -Port" & goto next_arg)
if /i "%~1"=="--mirror" (set "PS_ARGS=%PS_ARGS% -Mirror" & goto next_arg)
if /i "%~1"=="--no-browser" (set "PS_ARGS=%PS_ARGS% -NoBrowser" & goto next_arg)
if /i "%~1"=="--reinstall" (set "PS_ARGS=%PS_ARGS% -Reinstall" & goto next_arg)
if /i "%~1"=="--lan-host" (set "PS_ARGS=%PS_ARGS% -LanHost" & goto next_arg)
if /i "%~1"=="--tls-cert" (set "PS_ARGS=%PS_ARGS% -TlsCert" & goto next_arg)
if /i "%~1"=="--tls-key" (set "PS_ARGS=%PS_ARGS% -TlsKey" & goto next_arg)
set "PS_ARGS=%PS_ARGS% %1"
:next_arg
shift /1
goto parse_args
:run_ps
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"%PS_ARGS%
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
