# OpenInspect Vision — one-command start (cmd.exe wrapper for start.ps1)
@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
