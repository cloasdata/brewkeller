@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHONW=%ROOT%runtime\pythonw.exe"
set "PYTHON=%ROOT%runtime\python.exe"
set "ENTRY=%ROOT%app\run_portable.py"

if not exist "%ENTRY%" (
    echo Required BrewKeller files are missing. Extract the full ZIP archive before starting BrewKeller.
    pause
    exit /b 1
)

set "RUN_CONSOLE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--console" set "RUN_CONSOLE=1"
    if /I "%%~A"=="--no-tray" set "RUN_CONSOLE=1"
    if /I "%%~A"=="--help" set "RUN_CONSOLE=1"
    if /I "%%~A"=="-h" set "RUN_CONSOLE=1"
)

if "%RUN_CONSOLE%"=="1" (
    "%PYTHON%" "%ENTRY%" %*
    exit /b %ERRORLEVEL%
)

if exist "%PYTHONW%" (
    start "" "%PYTHONW%" "%ENTRY%" %*
    exit /b 0
)

"%PYTHON%" "%ENTRY%" %*
exit /b %ERRORLEVEL%
