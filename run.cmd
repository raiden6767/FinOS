@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 goto folder_failed
set "FINOS_PYTHON=.venv\Scripts\python.exe"

if exist "%FINOS_PYTHON%" goto verify_environment
if exist ".venv" goto bad_environment
:create_environment
echo Creating the FinOS Python environment...
where py >nul 2>&1
if errorlevel 1 goto use_python
py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto use_python
py -3 -m venv .venv
if errorlevel 1 goto setup_failed
goto verify_environment

:use_python
python -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto missing_python
python -m venv .venv
if errorlevel 1 goto setup_failed

:verify_environment
"%FINOS_PYTHON%" -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto bad_environment
"%FINOS_PYTHON%" -c "import flask,re,yfinance,exchange_calendars,cryptography,pypdf,PIL,defusedxml; from importlib.metadata import version; match=re.fullmatch(r'3\.1\.(\d+)',version('Flask')); raise SystemExit(not match or int(match[1]) < 3)" >nul 2>&1
if not errorlevel 1 goto run_program
echo Installing FinOS requirements...
"%FINOS_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto setup_failed

:run_program
if /i "%~1"=="--check" goto check_program
echo Open the local address printed below.
echo Keep this window open. Press Ctrl+C to stop the server.
"%FINOS_PYTHON%" launch.py
set "FINOS_EXIT=%ERRORLEVEL%"
if not "%FINOS_EXIT%"=="0" goto server_failed
goto finish

:check_program
"%FINOS_PYTHON%" -m unittest discover -s tests -v
set "FINOS_EXIT=%ERRORLEVEL%"
goto finish

:folder_failed
echo FinOS could not open its project folder.
set "FINOS_EXIT=1"
goto show_error

:missing_python
echo FinOS needs Python 3.10 or later. Install it and enable the Python launcher or PATH.
goto failed

:bad_environment
if defined FINOS_RETRIED goto setup_failed
set "FINOS_RETRIED=1"
set "FINOS_BACKUP=.venv-backup-%RANDOM%"
echo Saving incompatible environment as %FINOS_BACKUP%
ren ".venv" "%FINOS_BACKUP%"
if not errorlevel 1 goto create_environment
goto failed

:setup_failed
echo FinOS setup failed. Check the output above and rerun run.cmd.

:failed
set "FINOS_EXIT=1"
popd
goto show_error

:server_failed
echo FinOS stopped with exit code %FINOS_EXIT%.
popd

:show_error
if /i "%~1"=="--check" exit /b %FINOS_EXIT%
echo.
echo The error above may explain why FinOS could not start.
pause
exit /b %FINOS_EXIT%

:finish
popd
exit /b %FINOS_EXIT%
