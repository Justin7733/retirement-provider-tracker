@echo off
rem Run one step:       .\step 7
rem Type your own SQL:  .\step      (leave with \q)
cd /d "%~dp0"
python tools\db.py start >nul
set PGCLIENTENCODING=UTF8
set PGOPTIONS=-c client_min_messages=warning
set PSQL=tools\pgsql\bin\psql.exe -h localhost -p 5435 -U plans -d plans -X -P pager=off
if "%~1"=="" (
  %PSQL%
  exit /b
)
for %%f in (sql\0%~1_*.sql) do (
  echo Running %%f
  %PSQL% -q -v ON_ERROR_STOP=1 -f "%%f"
  exit /b
)
echo There is no step %~1. Use 1 to 8.
exit /b 1
