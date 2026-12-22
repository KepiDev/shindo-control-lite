@echo off
python -B "%~dp0dashboard.py" %*
exit /b %ERRORLEVEL%