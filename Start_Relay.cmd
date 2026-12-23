@echo off
cd /d "%~dp0"
python -m relay serve --open
if errorlevel 1 pause
