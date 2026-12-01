@echo off
cd /d "%~dp0"
if not exist .venv (py -3 -m venv .venv)
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if not defined SETUP_TOKEN set /p SETUP_TOKEN=Zadaj vlastny SETUP_TOKEN pre prve spustenie: 
if not defined SECRET_KEY set SECRET_KEY=local-development-only-secret-change-before-public-deploy
set APP_ENV=development
python app.py
pause
