@echo off
rem Rate als Argument, Standard 800:  2_program.bat 2000
set R=%1
if "%R%"=="" set R=800
cd /d "%~dp0"
set V=C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat
call "%V%" -mode batch -nojournal -source program.tcl -log builds\program.log -tclargs %R%
pause
