@echo off
rem Fenster B: Bruecke PC - FPGA. Port als Argument, Standard COM12 (CH340 am UART-Anschluss)
set PORT=%1
if "%PORT%"=="" set PORT=COM12
python -m litex.tools.litex_server --uart --uart-port %PORT% --uart-baudrate 460800
pause
