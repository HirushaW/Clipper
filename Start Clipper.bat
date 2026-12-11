@echo off
setlocal EnableExtensions
title Clipper
cd /d "%~dp0"

echo ==================================================================
echo   Clipper laptop worker - makes the clips you ask for on the
echo   Clipper website and saves them to your Google Drive.
echo   Only clip videos you own or have permission to clip.
echo ==================================================================
echo.

rem Programs installed by winget are linked here; make them visible in this window.
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"

rem ------------------------------------------------------------------
rem 1. Python (only needed the first time, to create the .venv folder)
rem ------------------------------------------------------------------
if exist ".venv\Scripts\python.exe" goto have_venv

call :find_python
if defined PY goto make_venv
echo [1/4] Python was not found. Installing Python 3.12 (one time only) ...
call :need_winget || goto fail
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :find_python
if defined PY goto make_venv
echo.
echo Could not install Python automatically.
echo Install Python 3.12 from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH". Then double-click this file again.
goto fail

:make_venv
echo [1/4] Creating Clipper's own Python folder (.venv) ...
"%PY%" -m venv .venv
if errorlevel 1 goto fail

:have_venv
echo [1/4] Python OK

rem ------------------------------------------------------------------
rem 2. FFmpeg (cuts and renders the clips)
rem ------------------------------------------------------------------
call :find_winget_tools
where ffmpeg >nul 2>nul
if not errorlevel 1 goto have_ffmpeg
echo [2/4] FFmpeg was not found. Installing it (one time only) ...
call :need_winget || goto fail
winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
call :find_winget_tools
where ffmpeg >nul 2>nul
if not errorlevel 1 goto have_ffmpeg
echo.
echo FFmpeg was installed but this window can't see it yet.
echo Close this window and double-click "Start Clipper.bat" again.
goto fail
:have_ffmpeg
echo [2/4] FFmpeg OK

rem ------------------------------------------------------------------
rem 3. Deno (yt-dlp needs it for YouTube links; local files work without it)
rem ------------------------------------------------------------------
call :find_winget_tools
where deno >nul 2>nul
if not errorlevel 1 goto have_deno
echo [3/4] Installing Deno for YouTube links (one time only) ...
where winget >nul 2>nul
if not errorlevel 1 winget install -e --id DenoLand.Deno --accept-package-agreements --accept-source-agreements
call :find_winget_tools
where deno >nul 2>nul
if errorlevel 1 echo       Deno not found yet. Video files still work; for YouTube links, restart this file later.
:have_deno
echo [3/4] Deno step done

rem ------------------------------------------------------------------
rem 4. Get the newest Clipper (if this folder came from git) and its Python packages
rem ------------------------------------------------------------------
if exist ".git" (
  where git >nul 2>nul && git pull --ff-only --quiet
)
fc /b pyproject.toml ".venv\installed-pyproject.toml" >nul 2>nul
if not errorlevel 1 goto have_packages
echo [4/4] Installing Clipper's parts. The first time takes a few minutes ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e ".[laptop]"
if errorlevel 1 goto fail
copy /y pyproject.toml ".venv\installed-pyproject.toml" >nul
:have_packages
".venv\Scripts\python.exe" -m pip install -q -U "yt-dlp[default]"
echo [4/4] Packages OK
echo.
echo Starting the Clipper worker. Keep this window open (you can minimise it).
echo The first time it asks for the pairing code from the website and opens
echo Google sign-in to connect your Drive.
echo.
:run
".venv\Scripts\python.exe" -m clipper worker
if errorlevel 3 if not errorlevel 4 (
  echo Restarting after an update ...
  goto run
)
if errorlevel 1 goto fail
goto end

rem ------------------------------------------------------------------
:find_python
set "PY="
for /f "delims=" %%i in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY for /f "delims=" %%i in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY exit /b 0
"%PY%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 set "PY="
exit /b 0

:need_winget
where winget >nul 2>nul
if not errorlevel 1 exit /b 0
echo.
echo "winget" is missing. Update "App Installer" from the Microsoft Store,
echo or install the missing program by hand (see README.md), then try again.
exit /b 1

rem winget sometimes doesn't create its Links shortcuts; look in its Packages folder instead.
:find_winget_tools
set "WGP=%LOCALAPPDATA%\Microsoft\WinGet\Packages"
if not exist "%WGP%" exit /b 0
for /d %%D in ("%WGP%\Gyan.FFmpeg*") do for /d %%V in ("%%D\*") do if exist "%%V\bin\ffmpeg.exe" set "PATH=%%V\bin;%PATH%"
for /d %%D in ("%WGP%\DenoLand.Deno*") do if exist "%%D\deno.exe" set "PATH=%%D;%PATH%"
exit /b 0

:fail
echo.
echo Something went wrong. Read the message above, or see "Problems and fixes" in README.md.
pause
exit /b 1

:end
endlocal
