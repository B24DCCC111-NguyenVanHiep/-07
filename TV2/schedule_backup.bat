@echo off
setlocal
set "SC=%~1"
if "%SC%"=="" set "SC=DAILY"
if /i "%SC%"=="HOURLY" (
    schtasks /Create /TN "EcomBackup" /SC HOURLY /TR "\"%~dp0backup_db.bat\" nopause" /F
) else (
    schtasks /Create /TN "EcomBackup" /SC DAILY /ST 02:00 /TR "\"%~dp0backup_db.bat\" nopause" /F
)
echo Xem trang thai: schtasks /Query /TN EcomBackup /V /FO LIST
