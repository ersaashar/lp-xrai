@echo off
rem Run XRAI from a source checkout or an extracted release archive.
rem Usage:  script\run-app.cmd
rem Prereqs: uv on PATH (https://docs.astral.sh/uv/), backend\config.json,
rem          an OpenVINO export under backend\models, script\web-dist.zip.
rem Stop: close the "xrai backend" window.
rem Set XRAI_NO_PAUSE=1 to keep failure messages from waiting for a keypress.
setlocal EnableDelayedExpansion
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "URL=http://127.0.0.1:18000/"

where uv >NUL 2>&1 || (
  echo ERROR: uv not found on PATH. Install it from https://docs.astral.sh/uv/
  goto :fail
)

"%SystemRoot%\System32\curl.exe" -f -s -o NUL --max-time 2 "%URL%api/health"
if not errorlevel 1 (
  rem A running backend keeps the model it loaded at startup; say which one so a
  rem replaced model folder is not mistaken for "nothing happened".
  set "RUNNING_MODEL="
  for /f "usebackq delims=" %%m in (`powershell -NoProfile -Command "try{(Invoke-RestMethod '%URL%api/config').model_metadata.model_name}catch{''}" 2^>nul`) do set "RUNNING_MODEL=%%m"
  if defined RUNNING_MODEL (
    echo Backend already running at %URL% with model: !RUNNING_MODEL!
  ) else (
    echo Backend already running at %URL%
  )
  echo Close the "xrai backend" window and re-run to load a replaced model.
  start "" "%URL%"
  exit /b 0
)

if not exist "%ROOT%\backend\config.json" if exist "%ROOT%\backend\config.example.json" (
  copy /y "%ROOT%\backend\config.example.json" "%ROOT%\backend\config.json" >NUL
  echo Created backend\config.json from config.example.json.
  echo Edit camera.source, device_info.pic_name and middleware settings there.
)

rem Check any export under models\ rather than a fixed folder name, so versioned
rem directories (best_int8_openvino_model7) work; the backend resolves the path
rem from inference.model_path in config.json. Scope to the threat model prefix:
rem the baggage export is 512x512 and cannot serve as the 640x640 detector.
set "MODEL_FOUND="
for /d %%D in ("%ROOT%\backend\models\best_int8_openvino_model*") do if exist "%%D\*.xml" set "MODEL_FOUND=%%D"
if not defined MODEL_FOUND (
  echo ERROR: no threat model found under backend\models.
  echo Copy best_int8_openvino_model^<version^> into backend\models.
  goto :fail
)
echo Using model: %MODEL_FOUND%

rem Always re-extract: frontend/dist survives an in-place update and would pair
rem an old UI with newer backend code.
if not exist "%ROOT%\script\web-dist.zip" (
  echo ERROR: script\web-dist.zip not found.
  echo Restore it, or run "make build-dist-zip" on a build machine.
  goto :fail
)
if exist "%ROOT%\frontend\dist" rmdir /s /q "%ROOT%\frontend\dist"
echo Extracting prebuilt web UI...
"%SystemRoot%\System32\tar.exe" -xf "%ROOT%\script\web-dist.zip" -C "%ROOT%\frontend"
if errorlevel 1 (
  echo ERROR: failed to extract script\web-dist.zip
  goto :fail
)
if not exist "%ROOT%\frontend\dist\index.html" (
  echo ERROR: script\web-dist.zip is corrupt: dist\index.html missing.
  goto :fail
)

rem Source mode: no launch token, so browser writes are allowed.
set "XRAI_LOCAL_TOKEN="
set "XRAI_APP_VERSION=dev"
rem No .git in an extracted archive; CI bumps this version and the tag together.
for /f "usebackq tokens=2 delims=:, " %%v in (`findstr /r /c:"\"version\"" "%ROOT%\frontend\package.json" 2^>nul`) do set "XRAI_APP_VERSION=v%%~v"

echo Syncing Python environment (first run downloads dependencies)...
pushd "%ROOT%\backend"
uv sync --frozen --no-dev
if errorlevel 1 (
  popd
  echo ERROR: uv sync failed. Fix the error above and re-run.
  goto :fail
)
popd

echo Starting XRAI backend...
start "xrai backend" /D "%ROOT%\backend" cmd /k uv run --frozen --no-dev uvicorn app.main:app --host 127.0.0.1 --port 18000

echo Waiting for %URL% (first model load can take a minute)...
set "READY="
for /l %%i in (1,1,120) do if not defined READY (
  "%SystemRoot%\System32\curl.exe" -f -s -o NUL --max-time 2 "%URL%api/health"
  if not errorlevel 1 (set "READY=1") else (ping -n 2 127.0.0.1 >NUL)
)

if not defined READY (
  echo ERROR: backend did not become ready.
  echo Check the "xrai backend" window for errors; port 18000 may be in use.
  goto :fail
)

echo XRAI ready. Close the "xrai backend" window to stop.
start "" "%URL%"
exit /b 0

:fail
echo.
if not defined XRAI_NO_PAUSE (
  echo Press any key to close...
  pause >NUL
)
exit /b 1
