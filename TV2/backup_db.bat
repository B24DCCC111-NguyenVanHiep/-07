@echo off
chcp 65001 >nul
setlocal enableextensions
if /i "%~1"=="nopause" set "NO_PAUSE=1"
if not defined DB_HOST   set "DB_HOST=127.0.0.1"
if not defined DB_NAME   set "DB_NAME=ecommerce_db"
if not defined DB_USER   set "DB_USER=ecom_backup"
if not defined DB_PASS   set "DB_PASS=Backup@2026!"
if not defined KEEP_DAYS set "KEEP_DAYS=14"
set "BACKUP_DIR=%~dp0backups"
set "LOG_FILE=%BACKUP_DIR%\backup_history.log"
if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

set "DUMP="
where mysqldump >nul 2>nul && set "DUMP=mysqldump"
if defined DUMP goto :have_dump
for %%V in (8.4 8.3 8.2 8.1 8.0 5.7) do if exist "C:\Program Files\MySQL\MySQL Server %%V\bin\mysqldump.exe" if not defined DUMP set "DUMP=C:\Program Files\MySQL\MySQL Server %%V\bin\mysqldump.exe"
:have_dump
if not defined DUMP (
    echo [LOI] Khong tim thay mysqldump.exe. Them thu muc bin cua MySQL vao PATH hoac sua file nay.
    set "RC=1" & goto :end
)

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%I"
set "BACKUP_FILE=%BACKUP_DIR%\%DB_NAME%_%TS%.sql"
echo ============================================================================
echo Dang sao luu [%DB_NAME%] -^> %BACKUP_FILE%

set "MYSQL_PWD=%DB_PASS%"
"%DUMP%" -h %DB_HOST% -u %DB_USER% --single-transaction --no-tablespaces --default-character-set=utf8mb4 --result-file="%BACKUP_FILE%" %DB_NAME%
set "RC=%errorlevel%"
set "MYSQL_PWD="
if not "%RC%"=="0" goto :failed

set "HASH="
for /f "skip=1 tokens=*" %%H in ('certutil -hashfile "%BACKUP_FILE%" SHA256') do if not defined HASH set "HASH=%%H"
set "HASH=%HASH: =%"
>"%BACKUP_FILE%.sha256" echo %HASH%  %DB_NAME%_%TS%.sql
for %%A in ("%BACKUP_FILE%") do set "SIZE=%%~zA"
echo [THANH CONG] %SIZE% bytes, SHA-256 %HASH%
>>"%LOG_FILE%" echo %TS% SUCCESS file=%DB_NAME%_%TS%.sql size=%SIZE% sha256=%HASH%
forfiles /p "%BACKUP_DIR%" /m "%DB_NAME%_*.sql" /d -%KEEP_DAYS% /c "cmd /c del @path @path.sha256" >nul 2>nul
goto :end

:failed
echo [THAT BAI] mysqldump ma loi %RC%. Kiem tra tai khoan %DB_USER% va mat khau.
>>"%LOG_FILE%" echo %TS% FAILED errorcode=%RC%
if exist "%BACKUP_FILE%" del "%BACKUP_FILE%"

:end
echo ============================================================================
if not defined NO_PAUSE pause
exit /b %RC%
