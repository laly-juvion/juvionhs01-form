@echo off
REM One-time setup of the weekly form update. Double-click this file.
REM   1. stores the Formspree read-only API key on this computer
REM   2. checks that Formspree matches the CSV already on disk
REM   3. runs the update once
REM   4. schedules it for every Monday at 11:30
REM It stops at the first step that fails, so nothing is scheduled by mistake.
REM
REM To stop the weekly run later: open Task Scheduler in Windows and delete
REM "Juvion JHS-6 weekly form update".

cd /d "%~dp0.."

echo Step 1 of 4: Formspree key
python scripts\weekly_update.py --set-key
if errorlevel 1 goto failed

echo.
echo Step 2 of 4: comparing Formspree with the current CSV
python scripts\weekly_update.py --check
if errorlevel 1 goto failed

echo.
echo Step 3 of 4: first update, this can take a minute
python scripts\weekly_update.py
if errorlevel 1 goto failed

echo.
echo Step 4 of 4: weekly schedule
python scripts\weekly_update.py --schedule
if errorlevel 1 goto failed

echo.
echo All done. Tell Claude that the setup worked.
goto end

:failed
echo.
echo Setup stopped. Nothing was scheduled. Tell Claude what the message above says.

:end
echo.
pause
