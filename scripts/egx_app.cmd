@echo off
rem EGX Quant Lab browser interface (this PC only). Double-click, or run from a terminal: egx_app.cmd [-Mode real] [-Port 8765]
rem -ExecutionPolicy Bypass applies to this one PowerShell process only; no Windows setting is changed.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0egx_app.ps1" %*
