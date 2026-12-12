@echo off
rem ddr-shmoo-GUI fuer das A7-Lite. Vorher 3_server.bat starten (oder Port SIM in der GUI waehlen).
cd /d "%~dp0app"
start "" http://127.0.0.1:8771
python -m host.server
pause
