@echo off
REM One-time setup of the Neon database for TIG CRM. Double-click this file in the project folder.
REM Needs: .env (copy neon.env.txt to .env first), and the .venv from INSTALL_AND_RUN.bat.
cd /d "%~dp0"
if not exist .env (
  if exist neon.env.txt (copy /Y neon.env.txt .env >nul) else (echo .env not found. Copy neon.env.txt here first. & pause & exit /b 1)
)
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate
pip install -q -r requirements.txt
echo.
echo === 1/3 Creating tables on Neon ===
python manage.py tigmigrate || (echo FAILED & pause & exit /b 1)
echo.
echo === 2/3 Creating the TIG Group company and admin ===
python manage.py seedtig
echo.
echo === 3/3 Creating teams, users and full demo data ===
python manage.py seedteams --full-demo --reset-passwords --out passwords.csv || (echo FAILED & pause & exit /b 1)
echo.
echo DONE. Passwords are in passwords.csv - share them, then delete that file. The admin password was shown above (step 2) only once.
pause
