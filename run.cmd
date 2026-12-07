@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "FINOS_PYTHON=.venv\Scripts\python.exe"

if exist "%FINOS_PYTHON%" goto verify_environment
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
"%FINOS_PYTHON%" -c "import flask,re; from importlib.metadata import version; match=re.fullmatch(r'3\.1\.(\d+)',version('Flask')); raise SystemExit(not match or int(match[1]) < 3)" >nul 2>&1
if not errorlevel 1 goto run_program
echo Installing FinOS requirements...
"%FINOS_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto setup_failed

:run_program
if /i "%~1"=="--check" goto check_program
echo Open the local address printed below.
echo Keep this window open. Press Ctrl+C to stop the server.
"%FINOS_PYTHON%" -m flask --app finos run --host 127.0.0.1
goto finish

:check_program
"%FINOS_PYTHON%" -m unittest discover -s tests -v
goto finish

:missing_python
echo FinOS needs Python 3.10 or later. Install it and enable the Python launcher or PATH.
goto failed

:bad_environment
echo The existing .venv is unavailable or uses an older Python. Rename it and run this file again.
goto failed

:setup_failed
echo FinOS setup failed. Check the output above and rerun run.cmd.

:failed
popd
exit /b 1

:finish
set "FINOS_EXIT=%ERRORLEVEL%"
popd
exit /b %FINOS_EXIT%
