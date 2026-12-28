@echo off
cd /d "%~dp0"
myvenv\Scripts\python.exe job_scraper.py >> scraper.log 2>&1
