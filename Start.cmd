@echo off
title Etsy AI Commerce Manager
echo.
echo   Etsy AI Commerce Manager
echo   Your browser will open by itself. Keep this window open while you work.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev.ps1" -Production -Open
if errorlevel 1 (
  echo.
  echo   Something went wrong. The message above says what.
  pause
)
