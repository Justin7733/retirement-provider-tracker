@echo off
rem Download, load, check and publish. Safe to run again.
cd /d "%~dp0"
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% pipeline.py %*
