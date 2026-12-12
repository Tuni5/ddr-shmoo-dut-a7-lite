@echo off
rem Vivado-Build eines LiteX-Entwurfs. Rate als Argument, Standard 800:  1_build.bat 2000
set R=%1
if "%R%"=="" set R=800
set V=C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat
if not exist "%V%" (echo Vivado nicht gefunden: %V% & pause & exit /b 1)
if not exist "%~dp0builds\bist_%R%\gateware\microphase_a7_lite.tcl" (echo Kein Build builds\bist_%R% & pause & exit /b 1)
cd /d "%~dp0builds\bist_%R%\gateware"
if exist microphase_a7_lite.bit del microphase_a7_lite.bit
call "%V%" -mode batch -nojournal -source microphase_a7_lite.tcl -log vivado.log
if not exist microphase_a7_lite.bit if exist microphase_a7_lite_route.dcp (
  echo.
  echo Kein Bitstream, aber geroutet: schreibe ihn mit herabgestuften DRC-Pruefungen ...
  call "%V%" -mode batch -nojournal -source "%~dp0app\tools\a7lite_bit.tcl" -log vivado_bit.log
)
echo.
if exist microphase_a7_lite.bit (echo FERTIG: builds\bist_%R%\gateware\microphase_a7_lite.bit) else (echo FEHLER: siehe builds\bist_%R%\gateware\vivado.log)
pause
