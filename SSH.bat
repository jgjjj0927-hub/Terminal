@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title OpenSSH Server Installer

:: --- admin check ---
net session >nul 2>&1
if errorlevel 1 (
    echo [!] Administrator rights required. Relaunching...
    powershell -NoProfile -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

echo ============================================
echo   OpenSSH Server Installer for Windows
echo ============================================
echo.

:: --- 1. check if capability already installed (locale-proof) ---
echo [1/5] Checking for existing OpenSSH Server...
set "SSH_INSTALLED=0"
for /f "delims=" %%A in ('powershell -NoProfile -Command ^
    "(Get-WindowsCapability -Online -Name OpenSSH.Server*).State"') do (
    if /i "%%A"=="Installed" set "SSH_INSTALLED=1"
)

if "!SSH_INSTALLED!"=="1" (
    echo     [OK] OpenSSH Server is already installed.
    goto START_SERVICE
)

:: --- 2. install capability ---
echo [2/5] Installing OpenSSH Server (may take a minute)...
powershell -NoProfile -Command "Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0" >nul
if errorlevel 1 (
    echo     [X] Installation failed. Check internet / Windows Update.
    pause
    exit /b 1
)
echo     [OK] Component installed.

:START_SERVICE

:: --- 3. start service ---
echo [3/5] Starting sshd service...
sc query sshd >nul 2>&1
if errorlevel 1 (
    echo     [X] sshd service not found. Installation may have failed.
    pause
    exit /b 1
)

sc query sshd | findstr /I "RUNNING" >nul
if errorlevel 1 (
    net start sshd >nul 2>&1
    if errorlevel 1 (
        echo     [!] net start failed, trying PowerShell...
        powershell -NoProfile -Command "Start-Service sshd"
    )
)
sc query sshd | findstr /I "RUNNING" >nul
if errorlevel 1 (
    echo     [X] Could not start sshd. Check Event Viewer.
    pause
    exit /b 1
)
echo     [OK] Service is running.

:: --- 4. set auto start ---
echo [4/5] Setting startup type to Automatic...
sc config sshd start= auto >nul
if errorlevel 1 (
    echo     [!] Could not set auto start.
) else (
    echo     [OK] Startup type: Automatic.
)

:: --- 5. firewall rule for port 22 ---
echo [5/5] Opening port 22 in Windows Firewall...
powershell -NoProfile -Command ^
    "if (-not (Get-NetFirewallRule -DisplayName 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue)) { New-NetFirewallRule -DisplayName 'OpenSSH-Server-In-TCP' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow | Out-Null; Write-Output 'created' } else { Write-Output 'exists' }" > "%TEMP%\_ssh_fw.txt"
set /p FW_RESULT=<"%TEMP%\_ssh_fw.txt"
del "%TEMP%\_ssh_fw.txt" >nul 2>&1
echo     [OK] Firewall rule: !FW_RESULT!

echo.
echo ============================================
echo   DONE
echo ============================================
echo.
echo   Service status:
sc query sshd | findstr /I "STATE"
echo.
echo   Connect from another machine:
echo     ssh %USERNAME%@%COMPUTERNAME%
echo   or by IP:
echo     ssh %USERNAME%@192.168.x.x
echo.
echo   Password = your Windows account password.
echo.
pause
endlocal
