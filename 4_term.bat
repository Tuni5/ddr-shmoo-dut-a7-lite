@echo off
rem Fenster C: BIOS-Konsole ueber die Bruecke. Vorher 3_server.bat. Rate als Argument, Standard 800. Ende mit Strg+C.
set R=%1
if "%R%"=="" set R=800
cd /d "%~dp0"
python app\tools\xterm.py builds\bist_%R%\csr.csv
pause
