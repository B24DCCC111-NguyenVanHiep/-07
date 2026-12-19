@echo off
chcp 65001 >nul
setlocal enableextensions
if not defined DB_HOST    set "DB_HOST=127.0.0.1"
if not defined DB_NAME    set "DB_NAME=ecommerce_db"
if not defined RESTORE_USER set "RESTORE_USER=ecom_restore"
if not defined RESTORE_PASS set "RESTORE_PASS=Restore@2026!"
set "BACKUP_DIR=%~dp0backups"

if "%~1"=="" (
    echo Cac ban sao luu hien co:
    dir /b "%BACKUP_DIR%\*.sql" 2>nul
    set /p "SQL_FILE=Nhap duong dan file .sql: "
) else (
    set "SQL_FILE=%~1"
)
if not exist "%SQL_FILE%" (
    echo [LOI] Khong tim thay file: %SQL_FILE%
    set "RC=1" & goto :end
)

if not exist "%SQL_FILE%.sha256" goto :skip_sha
set "EXPECT=" & set "ACTUAL="
for /f "usebackq tokens=1" %%H in ("%SQL_FILE%.sha256") do set "EXPECT=%%H"
for /f "skip=1 tokens=*" %%H in ('certutil -hashfile "%SQL_FILE%" SHA256') do if not defined ACTUAL set "ACTUAL=%%H"
if defined ACTUAL set "ACTUAL=%ACTUAL: =%"
if /i not "%EXPECT%"=="%ACTUAL%" (
    echo [LOI] SHA-256 khong khop - file sao luu bi sua hoac hong. Dung phuc hoi.
    set "RC=2" & goto :end
)
:skip_sha

set "MYSQL="
where mysql >nul 2>nul && set "MYSQL=mysql"
if defined MYSQL goto :have_mysql
for %%V in (8.4 8.3 8.2 8.1 8.0 5.7) do if exist "C:\Program Files\MySQL\MySQL Server %%V\bin\mysql.exe" if not defined MYSQL set "MYSQL=C:\Program Files\MySQL\MySQL Server %%V\bin\mysql.exe"
:have_mysql
if not defined MYSQL (
    echo [LOI] Khong tim thay mysql.exe - them thu muc bin cua MySQL vao PATH.
    set "RC=1" & goto :end
)

echo Se GHI DE du lieu cua [%DB_NAME%] bang file: %SQL_FILE%
set /p "OK=Go YES de xac nhan: "
if /i not "%OK%"=="YES" (
    echo Da huy.
    set "RC=3" & goto :end
)

set "MYSQL_PWD=%RESTORE_PASS%"
"%MYSQL%" -h %DB_HOST% -u %RESTORE_USER% --default-character-set=utf8mb4 %DB_NAME% < "%SQL_FILE%"
set "RC=%errorlevel%"
set "MYSQL_PWD="
if "%RC%"=="0" (
    echo [THANH CONG] Da phuc hoi. Kiem tra lai don hang tren Web hoac: SELECT COUNT(*) FROM orders;
) else (
    echo [THAT BAI] Ma loi %RC%.
)

:end
pause
exit /b %RC%
