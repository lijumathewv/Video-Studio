@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File Start-WorkerBackground.ps1
