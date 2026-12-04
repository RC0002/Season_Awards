@echo off
REM Opens the desktop scraper app (ScraperWPF.exe), rebuilding it first when ScraperWPF.cs changed
cd /d "%~dp0"
powershell -NoProfile -Command "if (-not (Test-Path 'ScraperWPF.exe') -or (Get-Item 'ScraperWPF.cs').LastWriteTime -gt (Get-Item 'ScraperWPF.exe').LastWriteTime) { exit 1 }"
if errorlevel 1 (
    echo Building ScraperWPF.exe...
    call build_wpf.bat
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
start "" "%~dp0ScraperWPF.exe"
