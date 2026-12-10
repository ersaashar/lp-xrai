@echo off
setlocal EnableDelayedExpansion

rem Run XRAI from a released source archive: no git, no Node, no installer.
rem Usage:  script\setup-and-run.cmd [zip] [model-source-dir] [target-dir]
rem   zip               lp-xrai source archive; default: newest lp-xrai*.zip in
rem                     %USERPROFILE%\Downloads. Only read when target-dir is empty.
rem   model-source-dir  folder holding best_int8_openvino_model<version> and
rem                     baggage_int8_openvino_model (default: %USERPROFILE%\Downloads)
rem   target-dir        install folder (default: the folder this script runs from)
rem
rem A target-dir without script\run-app.cmd is filled from the zip; an existing
rem install is used as-is, so a re-run only refreshes models and launches.
rem Stop: close the "xrai backend" window.

set "ZIP=%~1"
set "SRC=%~2"
if not defined SRC set "SRC=%USERPROFILE%\Downloads"
for %%I in ("%SRC%") do set "SRC=%%~fI"

for %%I in ("%~dp0..") do set "SELF_DIR=%%~fI"
set "TARGET_DIR=%~3"
if not defined TARGET_DIR set "TARGET_DIR=%SELF_DIR%"
for %%I in ("%TARGET_DIR%") do set "TARGET_DIR=%%~fI"

if defined ZIP for %%I in ("%ZIP%") do set "ZIP=%%~fI"
if not defined ZIP (
  for /f "delims=" %%f in ('dir /b /a-d /o-d "%USERPROFILE%\Downloads\lp-xrai*.zip" 2^>nul') do if not defined ZIP set "ZIP=%USERPROFILE%\Downloads\%%f"
)

rem Validate the models before touching anything, so a bad folder fails fast.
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
if not exist "%TARGET_DIR%\script\run-app.cmd" (
  if not defined ZIP (
    echo ERROR: "%TARGET_DIR%" has no XRAI code and no source archive was found.
    echo Download lp-xrai-^<version^>.zip from the release page and pass its path,
    echo or unzip it and run this script from the unzipped folder.
    exit /b 1
  )
  if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"
  echo Extracting "!ZIP!"...
  "%SystemRoot%\System32\tar.exe" -xf "!ZIP!" -C "%TARGET_DIR%" --strip-components=1
  if errorlevel 1 (
    echo ERROR: failed to extract "!ZIP!".
    exit /b 1
  )
  if not exist "%TARGET_DIR%\script\run-app.cmd" (
    echo ERROR: "!ZIP!" is not an XRAI source archive ^(script\run-app.cmd missing^).
    exit /b 1
  )
) else (
  echo Using existing code in "%TARGET_DIR%".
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
call "%TARGET_DIR%\script\run-app.cmd"
exit /b %errorlevel%
