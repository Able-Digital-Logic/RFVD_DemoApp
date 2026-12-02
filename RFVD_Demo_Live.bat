@echo off
rem RFVD demo app launcher. See README.md.
cd /d "%~dp0"
if exist "%USERPROFILE%\anaconda3\Scripts\activate.bat" call "%USERPROFILE%\anaconda3\Scripts\activate.bat" "%USERPROFILE%\anaconda3"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Anaconda or Python 3.8 or newer with numpy and matplotlib.
  pause
  exit /b 1
)
python rfvd_demo.py --live %*
if errorlevel 1 pause
