@echo off
setlocal
cd /d "%~dp0"
echo === TIG CRM one-click install ===
set /p PGPASS=Enter your local PostgreSQL "postgres" password: 
set /p ADMINPASS=Choose admin password (min 12 chars, e.g. Tig-Crm-Pass-2026): 
set PSQL="C:\Program Files\PostgreSQL\16\bin\psql.exe"
if not exist %PSQL% (echo psql not found at %PSQL% - edit this file & pause & exit /b 1)
set PGPASSWORD=%PGPASS%
%PSQL% -U postgres -h localhost -c "DROP DATABASE IF EXISTS tigcrm_final" 
%PSQL% -U postgres -h localhost -c "CREATE DATABASE tigcrm_final"
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate
python -m pip install -q -r requirements.txt
for /f %%i in ('python -c "import secrets;print(secrets.token_urlsafe(50))"') do set SK=%%i
(
echo TIG_ENV=development
echo APP_URL=http://localhost:8001
echo SECRET_KEY=%SK%
echo ALLOWED_HOSTS=localhost,127.0.0.1
echo APP_DB_PASSWORD=TigApp2026Local
echo DATABASE_URL=postgresql://tig_app:TigApp2026Local@localhost:5432/tigcrm_final
echo MIGRATION_DATABASE_URL=postgresql://postgres:%PGPASS%@localhost:5432/tigcrm_final
echo SEED_TENANT_SLUG=tig
echo SEED_TENANT_NAME=TIG Group
echo SEED_ADMIN_EMAIL=admin@tiggroup.example
echo SEED_ADMIN_PASSWORD=%ADMINPASS%
) > .env
python manage.py tigmigrate || (pause & exit /b 1)
python manage.py seedtig
echo.
echo Open http://localhost:8001  ^|  Company ID: tig  ^|  Email: admin@tiggroup.example  ^|  Password: your chosen one
python manage.py runserver 8001
