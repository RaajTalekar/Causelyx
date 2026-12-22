@echo off
cd /d "%~dp0"
python -m causelyx serve %*
