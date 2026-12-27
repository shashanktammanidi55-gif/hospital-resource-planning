@echo off
rem Gets Python into the runtime folder if needed, then runs launch.py. Set NO_PAUSE=1 to skip the final pause.
setlocal DisableDelayedExpansion
title Hospital Resource Planning
set "MODE=%~1"
if "%MODE%"=="" set "MODE=start"
set "SYS=%SystemRoot%\System32"
set "NAME=cpython-3.14.11%%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
if not defined PYTHON_SITE set "PYTHON_SITE=https://github.com/astral-sh/python-build-standalone/releases/download/20261215"
set "HASH=2f672c11688b2da2978d8cdad544ae6b8260e015a913f0890b57855da0d7a69d"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

cd /d "%~dp0.." 2>nul
if errorlevel 1 goto badfolder
if not exist "launcher\launch.py" goto badfolder

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto portable
"%PY%" launcher\launch.py check >nul 2>nul
if not errorlevel 1 goto run

:portable
set "PY=runtime\python\python.exe"
if not exist "%PY%" goto getpython
"%PY%" -c "import ssl, sqlite3, pip" >nul 2>nul
if not errorlevel 1 goto run

:getpython
if not exist "%SYS%\curl.exe" goto oldwindows
if not exist "%SYS%\tar.exe" goto oldwindows
if not exist runtime mkdir runtime 2>nul
if not exist runtime goto readonly
echo First use: getting things ready. You need the internet for this step only.
call :checkhash
if not errorlevel 1 goto unpack
echo Downloading Python, 23 MB ...
"%SYS%\curl.exe" --location --fail --silent --show-error --retry 3 --connect-timeout 20 --output "runtime\python.part" "%PYTHON_SITE%/%NAME%"
if errorlevel 1 goto nodownload
call :checkhash
if errorlevel 1 goto baddownload

:unpack
echo Unpacking Python ...
if exist runtime\python.new rd /s /q runtime\python.new
if exist runtime\python rd /s /q runtime\python
mkdir runtime\python.new
"%SYS%\tar.exe" -xf "runtime\python.part" -C "runtime\python.new"
if errorlevel 1 goto badunpack
set TRIES=0
:place
move "runtime\python.new\python" "runtime\python" >nul 2>nul
if exist "runtime\python\python.exe" goto placed
set /a TRIES+=1
if %TRIES% geq 10 goto badunpack
"%SYS%\ping.exe" -n 2 127.0.0.1 >nul
goto place
:placed
rd /s /q runtime\python.new
del "runtime\python.part"

:run
"%PY%" launcher\launch.py %MODE%
if errorlevel 1 goto failed
exit /b 0

:checkhash
if not exist "runtime\python.part" exit /b 1
"%SYS%\certutil.exe" -hashfile "runtime\python.part" SHA256 | "%SYS%\find.exe" /i "%HASH%" >nul
exit /b %errorlevel%

:badfolder
echo PROBLEM
echo This folder cannot be used. Copy the whole project folder to your Desktop and try again.
goto failed
:readonly
echo PROBLEM
echo Files cannot be saved in this folder. Copy the whole project folder to your Desktop and try again.
goto failed
:oldwindows
echo PROBLEM
echo This needs Windows 10 version 1803 or later, or Windows 11.
goto failed
:nodownload
echo PROBLEM
echo Python could not be downloaded. Check the internet connection and try again.
goto failed
:baddownload
del "runtime\python.part" 2>nul
echo PROBLEM
echo The download was damaged and has been removed. Try again.
goto failed
:badunpack
echo PROBLEM
echo Python could not be unpacked. Check that there is 1.5 GB of free space and try again.
goto failed
:failed
echo.
if not defined NO_PAUSE pause
exit /b 1
