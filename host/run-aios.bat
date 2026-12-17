@echo off
rem AIOS one-click boot (Windows). Double-click this file.
rem Requires QEMU for Windows installed (https://qemu.weilnetz.de/w64/)
rem or qemu-system-x86_64.exe placed next to this script / on PATH.
rem Do NOT redistribute a bundled QEMU binary without its licence notices
rem (GPLv2/LGPL components) - see README.md.
setlocal
set DIR=%~dp0
set ISO=%DIR%runtime\aios.iso
set STATE=%DIR%runtime\state.img
if "%AIOS_RAM%"=="" set AIOS_RAM=192
set QEMU=%AIOS_QEMU%
if "%QEMU%"=="" if exist "%DIR%qemu-system-x86_64.exe" set QEMU=%DIR%qemu-system-x86_64.exe
if "%QEMU%"=="" if exist "C:\Program Files\qemu\qemu-system-x86_64.exe" set QEMU=C:\Program Files\qemu\qemu-system-x86_64.exe
if "%QEMU%"=="" set QEMU=qemu-system-x86_64.exe
if not exist "%ISO%" (echo Missing %ISO% & pause & exit /b 1)
if not exist "%DIR%runtime" mkdir "%DIR%runtime"
if not exist "%STATE%" (
  echo Creating fresh 1MiB state disk: %STATE%
  fsutil file createnew "%STATE%" 1048576 >nul
)
echo Booting AIOS - GUI window opens, serial shell in this console.
"%QEMU%" -machine accel=tcg -m %AIOS_RAM% -cdrom "%ISO%" ^
  -drive "file=%STATE%,format=raw,if=ide,index=0" ^
  -netdev user,id=n0 -device e1000,netdev=n0,romfile= -serial mon:stdio
pause
