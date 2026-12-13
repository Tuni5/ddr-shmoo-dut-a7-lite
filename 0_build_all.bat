@echo off
rem Baut die Raten in Vivado, die noch keinen Bitstream haben. Etwa 3 bis 10 Minuten je Rate.
rem   0_build_all.bat                alle fehlenden Raten
rem   0_build_all.bat 1800 2000      nur diese Raten, falls ihnen der Bitstream fehlt
rem   0_build_all.bat 800_odt50      Build mit 50 Ohm Eingangsabschluss (builds\bist_800_odt50)
rem   0_build_all.bat force 1400     diese Rate neu bauen, auch wenn ein Bitstream da ist
rem Ein abgebrochener Build hinterlaesst keinen Bitstream und wird beim naechsten Mal neu gebaut.
setlocal enabledelayedexpansion
cd /d "%~dp0"
set V=C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat
if not exist "%V%" (echo Vivado nicht gefunden: %V% & pause & exit /b 1)
set FORCE=0
set RATES=
for %%A in (%*) do (
  if /i "%%A"=="force" (set FORCE=1) else (set RATES=!RATES! %%A)
)
if "%RATES%"=="" set RATES=700 800 1000 1200 1400 1600 1800 2000 2200 2400 800_odt50 800_odt60 2000_odt50 2000_odt60

echo.
echo Stand:
set TODO=
for %%R in (%RATES%) do (
  set G=builds\bist_%%R\gateware
  set ST=bauen
  if exist "!G!\microphase_a7_lite.bit" if "!FORCE!"=="0" set ST=fertig
  if not exist "!G!\microphase_a7_lite.tcl" set ST=fehlt
  if "!ST!"=="fehlt" echo   %%R  kein Build-Ordner, uebersprungen
  if "!ST!"=="fertig" echo   %%R  fertig
  if "!ST!"=="bauen" (
    echo   %%R  wird gebaut
    set TODO=!TODO! %%R
  )
)
if "!TODO!"=="" (echo. & echo Nichts zu tun. & pause & exit /b 0)

for %%R in (!TODO!) do (
  echo.
  echo ===== bist_%%R  start !time! =====
  echo       Fortschritt: builds\bist_%%R\gateware\vivado.log
  pushd "builds\bist_%%R\gateware"
  if exist microphase_a7_lite.bit del microphase_a7_lite.bit
  call "%V%" -mode batch -nojournal -source microphase_a7_lite.tcl -log vivado.log > nul
  if not exist microphase_a7_lite.bit if exist microphase_a7_lite_route.dcp call "%V%" -mode batch -nojournal -source "%~dp0app\tools\a7lite_bit.tcl" -log vivado_bit.log > nul
  if exist microphase_a7_lite.bit (echo ===== bist_%%R  FERTIG !time! =====) else (echo ===== bist_%%R  FEHLER, siehe builds\bist_%%R\gateware\vivado.log =====)
  popd
)
echo.
echo ===== alle Builds durch  %time% =====
pause
