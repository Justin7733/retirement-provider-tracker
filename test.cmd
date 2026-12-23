@echo off
rem Runs every test on made-up filings in a separate database. Your real data is not touched.
cd /d "%~dp0"
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m unittest discover -s tests -v
