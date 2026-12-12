@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Run INSTALL_AND_RUN.bat first. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python manage.py tigmigrate || (pause & exit /b 1)
rem Background worker: sends queued email, delivers webhooks, reads the IMAP inbox (safe to close that window)
start "TIG CRM worker" cmd /k ".venv\Scripts\activate.bat && python manage.py runworker"
echo Open http://localhost:8001
python manage.py runserver 8001
