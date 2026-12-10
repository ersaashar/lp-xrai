@echo off
setlocal EnableDelayedExpansion

rem Fresh-clone smoke test: clone main, drop the OpenVINO exports into it, then
rem run script\run-app.cmd. Re-running updates the existing clone in place.
rem
rem Usage:  script\setup-and-run.cmd [model-source-dir] [target-dir]
rem   model-source-dir  folder holding best_int8_openvino_model<version> and
rem                     baggage_int8_openvino_model  (default: Downloads)
rem   target-dir        clone destination (default: %USERPROFILE%\lp-xrai)
rem
rem Re-running resets target-dir to origin/main, discarding edits made inside it.
rem Stop: close the "xrai backend" window.

rem Override REPO_URL to point at a fork or a local clone when testing this.
if not defined REPO_URL set "REPO_URL=https://github.com/ersaashar/lp-xrai.git"

set "SRC=%~1"
if not defined SRC set "SRC=%USERPROFILE%\Downloads"
for %%I in ("%SRC%") do set "SRC=%%~fI"

set "TARGET_DIR=%~2"
rem Default outside the repo: %CD% is unreliable, since double-clicking this file
rem sets it to <repo>\script, which would nest the clone inside the working tree.
if not defined TARGET_DIR set "TARGET_DIR=%USERPROFILE%\lp-xrai"
rem Normalize: strip trailing separators and resolve relative paths, so the
rem containment checks below cannot be sidestepped by "..\repo\sub\".
for %%I in ("%TARGET_DIR%") do set "TARGET_DIR=%%~fI"

rem Cloning lp-xrai from inside a checkout of lp-xrai would nest a repo inside
rem itself. Refuse any target under this repo, not just the direct child case.
rem Compared with a trailing separator so a sibling like lp-xrai2 does not match.
for %%I in ("%~dp0..") do set "SELF_DIR=%%~fI"
if /i "%TARGET_DIR%"=="%SELF_DIR%" (
  echo ERROR: target "%TARGET_DIR%" is this repo. Pass a different target-dir.
  exit /b 1
)
set "UNDER_TEST=%TARGET_DIR%"
set "UNDER_REST=!UNDER_TEST:%SELF_DIR%\=!"
if /i not "!UNDER_REST!"=="!UNDER_TEST!" (
  echo ERROR: target "%TARGET_DIR%" is inside this repo. Pass a different target-dir.
  exit /b 1
)

where git >NUL 2>&1
if errorlevel 1 (
  echo ERROR: git not found on PATH. Install Git for Windows first.
  exit /b 1
)

rem Validate the models before touching the network, so a bad folder fails fast.
rem The threat export is versioned (best_int8_openvino_model7) and several
rem exports can share one folder. Only an all-digits suffix counts as a version:
rem GTR falls back to string compare when either side is not numeric, and "_"
rem sorts above "9", so a folder like ..._base_model would otherwise win.
rem The unsuffixed name is the oldest export and counts as version 0.
set "THREAT_NAME="
set "THREAT_VER="
for /d %%D in ("%SRC%\best_int8_openvino_model*") do if exist "%%~fD\*.xml" (
  set "CAND=%%~nxD"
  set "VER=!CAND:best_int8_openvino_model=!"
  if not defined VER set "VER=0"
  set "DIGITS_ONLY=1"
  echo !VER!| findstr /r "^[0-9][0-9]*$" >NUL || set "DIGITS_ONLY="
  if defined DIGITS_ONLY (
    if not defined THREAT_VER (
      set "THREAT_NAME=!CAND!"
      set "THREAT_VER=!VER!"
    ) else if !VER! GTR !THREAT_VER! (
      set "THREAT_NAME=!CAND!"
      set "THREAT_VER=!VER!"
    )
  )
)
if not defined THREAT_NAME (
  echo ERROR: no best_int8_openvino_model^<version^> containing .xml under "%SRC%".
  exit /b 1
)
if not exist "%SRC%\baggage_int8_openvino_model\*.xml" (
  echo ERROR: baggage_int8_openvino_model containing .xml not found under "%SRC%".
  exit /b 1
)

echo [1/3] Preparing "%TARGET_DIR%"...
if exist "%TARGET_DIR%\.git" (
  git -C "%TARGET_DIR%" fetch --quiet origin main
  if errorlevel 1 (
    echo ERROR: git fetch failed in "%TARGET_DIR%".
    exit /b 1
  )
  git -C "%TARGET_DIR%" reset --hard --quiet origin/main
  if errorlevel 1 (
    echo ERROR: git reset failed in "%TARGET_DIR%".
    exit /b 1
  )
) else (
  if exist "%TARGET_DIR%" (
    echo ERROR: "%TARGET_DIR%" exists and is not a git clone. Delete it first.
    exit /b 1
  )
  git clone --quiet "%REPO_URL%" "%TARGET_DIR%"
  if errorlevel 1 (
    echo ERROR: failed to clone %REPO_URL%.
    exit /b 1
  )
)

echo [2/3] Copying OpenVINO models from "%SRC%"...
xcopy "%SRC%\%THREAT_NAME%" "%TARGET_DIR%\backend\models\%THREAT_NAME%\" /E /I /Y >NUL
if errorlevel 1 (
  echo ERROR: failed to copy "%THREAT_NAME%".
  exit /b 1
)
xcopy "%SRC%\baggage_int8_openvino_model" "%TARGET_DIR%\backend\models\baggage_int8_openvino_model\" /E /I /Y >NUL
if errorlevel 1 (
  echo ERROR: failed to copy baggage_int8_openvino_model.
  exit /b 1
)
echo Copied %THREAT_NAME% and baggage_int8_openvino_model.

echo [3/3] Starting application...
rem run-app.cmd creates backend\config.json from config.example.json and resolves
rem the export by name prefix, so a version other than the example's still loads.
call "%TARGET_DIR%\script\run-app.cmd"
exit /b %errorlevel%
