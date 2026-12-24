@echo off
setlocal
cd /d "%~dp0"
rem Commits the version bump, tags it and pushes; GitHub Actions builds and publishes.
rem Write release_notes\next.md first (python build.py --prepare-release).
".venv\Scripts\python.exe" build.py --ship %*
exit /b %errorlevel%
