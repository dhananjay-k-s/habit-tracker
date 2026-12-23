@echo off
rem Life Manager server: double-click for a menu, or type  server status / start / stop / restart / log
rem Guide: docs\SERVER.md
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\server.ps1" %*
