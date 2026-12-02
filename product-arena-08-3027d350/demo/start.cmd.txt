@echo off
rem ============================================================
rem  Double-click this file to open the demo page.
rem  Pure ASCII on purpose: cmd.exe decodes .cmd files with the
rem  console code page, so non-ASCII text here would be garbled.
rem ============================================================
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo   PDF layout demo - local server launcher
echo   =======================================
echo.

where node >nul 2>nul
if errorlevel 1 goto NONODE

where python >nul 2>nul
if errorlevel 1 (
  echo   [warn] "python" was not found on PATH.
  echo          The page needs Python + PyMuPDF to read PDFs.
  echo          The page will still open, but analysis will fail.
  echo          If you have Python somewhere else, set DEMO_PYTHON:
  echo              set DEMO_PYTHON=C:\path\to\python.exe
  echo.
)

echo   [1/2] starting local server on http://127.0.0.1:58902/ ...
start "pdf-layout-demo-server" /min cmd /c "node server.mjs"

timeout /t 3 /nobreak >nul
echo   [2/2] opening the page in your browser ...
start "" http://127.0.0.1:58902/

echo.
echo   Done. The server keeps running in the minimised window
echo   titled "pdf-layout-demo-server".
echo   Close that window when you are finished.
echo.
pause
exit /b 0

:NONODE
echo   [error] Node.js was not found on PATH.
echo           Install it from https://nodejs.org/ and run this file again.
echo.
pause
exit /b 1
