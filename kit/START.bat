@echo off
cd /d "%~dp0tools"
py -3 --version >nul 2>nul
if not errorlevel 1 goto have_py
python --version >nul 2>nul
if not errorlevel 1 goto have_python
echo Python is not installed. Install Python 3.8 or newer from python.org
echo and tick "Add python.exe to PATH". Then start this file again.
pause
exit /b 1
:have_python
echo This PC starts Python with "python", not "py". Type python where the cards say py.
python rfvd_lab.py status
goto done
:have_py
py rfvd_lab.py status
:done
echo.
echo Type the command shown above after "Run:".     All commands:    py rfvd_lab.py --help
cmd /k
