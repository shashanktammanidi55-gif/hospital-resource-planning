@echo off
if exist "%~dp0launcher\windows.bat" goto ready
echo Some files are missing. If you opened this from inside the zip, close it,
echo right-click the zip, choose Extract All, and try again from the new folder.
if not defined NO_PAUSE pause
exit /b 1
:ready
"%~dp0launcher\windows.bat" start
