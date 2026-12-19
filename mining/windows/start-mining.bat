@echo off
rem ==========================================================================
rem  Dabn Coin (DBNC) miner starter for Windows PCs.
rem
rem  1. Download XMRig for Windows (xmrig-...-windows-x64.zip) from
rem     https://github.com/xmrig/xmrig/releases and unzip it.
rem  2. Put this file in the same folder as xmrig.exe.
rem  3. Right-click this file, choose Edit, and fill in ADDRESS and POOL below.
rem  4. Double-click this file to start mining. Close the window to stop.
rem ==========================================================================

rem Your DBNC address, from the Dabn Coin wallet (Receive tab). Rewards go here.
set ADDRESS=PUT-YOUR-DBNC-ADDRESS-HERE

rem The mining gateway (host:port). 127.0.0.1:3333 is a gateway on this PC.
set POOL=127.0.0.1:3333

rem A name for this PC, so you can tell several computers apart on the dashboard.
set WORKER=%COMPUTERNAME%

rem Graphics cards: leave empty for CPU only (the fastest for DBNC),
rem set to --opencl for an AMD card, or --cuda for an NVIDIA card
rem (NVIDIA also needs the xmrig-cuda plugin in this folder).
set GPU=

rem ---- nothing to change below this line ----------------------------------
cd /d "%~dp0"
if "%ADDRESS%"=="PUT-YOUR-DBNC-ADDRESS-HERE" (
  echo Right-click start-mining.bat, choose Edit, and put your DBNC address after ADDRESS=
  pause
  exit /b 1
)
if not exist "xmrig.exe" (
  echo xmrig.exe is not in this folder. Put start-mining.bat next to xmrig.exe.
  pause
  exit /b 1
)
echo Mining Dabn Coin to %ADDRESS% through %POOL% as %WORKER% ...
xmrig.exe -o %POOL% -u %ADDRESS%.%WORKER% -p x -a rx/0 %GPU%
pause
