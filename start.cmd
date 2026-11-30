@echo off
rem BestBotAtomic: launcher. All logic is in start.ps1 next to this file.
rem Usage: start.cmd [-SelfTest] [-Upgrade] [-VerboseLog]
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 exit /b 1
