@echo off
python -B "%~dp0sc.py" %*
exit /b %ERRORLEVEL%
