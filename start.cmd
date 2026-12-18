@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "NAVSTORE_PYTHON="
set "NAVSTORE_FALLBACK="
set "NAVSTORE_PYTHON_311="
set "NAVSTORE_PYTHON_TAGS="

rem Query installed runtimes only. The bundled SQLCipher driver targets CPython 3.11 x64.
for /f "tokens=1" %%V in ('py -0p 2^>nul') do call :collect "%%V"
if defined NAVSTORE_PYTHON_311 call :probe py %NAVSTORE_PYTHON_311%
for %%V in (%NAVSTORE_PYTHON_TAGS%) do (
    if not defined NAVSTORE_PYTHON if /i not "%%V"=="%NAVSTORE_PYTHON_311%" call :probe py %%V
)
if not defined NAVSTORE_PYTHON call :probe python
if not defined NAVSTORE_PYTHON call :probe python3
if not defined NAVSTORE_PYTHON set "NAVSTORE_PYTHON=%NAVSTORE_FALLBACK%"
if defined NAVSTORE_PYTHON goto :launch

echo NavStore could not find a usable Python 3.11 or later.
echo Install 64-bit CPython 3.11 to use the bundled SQLCipher driver.
pause
exit /b 1

:launch
%NAVSTORE_PYTHON% app.py %*
set "NAVSTORE_EXIT=%errorlevel%"
if not "%NAVSTORE_EXIT%"=="0" pause
exit /b %NAVSTORE_EXIT%

:collect
set "NAVSTORE_TAG=%~1"
if /i "%NAVSTORE_TAG:~0,3%"=="-V:" goto :registered
if not "%NAVSTORE_TAG:~0,2%"=="-3" exit /b 0
:registered
set "NAVSTORE_PYTHON_TAGS=%NAVSTORE_PYTHON_TAGS% %NAVSTORE_TAG%"
if /i "%NAVSTORE_TAG%"=="-V:3.11" set "NAVSTORE_PYTHON_311=%NAVSTORE_TAG%"
if /i "%NAVSTORE_TAG%"=="-V:3.11-64" set "NAVSTORE_PYTHON_311=%NAVSTORE_TAG%"
if /i "%NAVSTORE_TAG%"=="-V:PythonCore/3.11" set "NAVSTORE_PYTHON_311=%NAVSTORE_TAG%"
if /i "%NAVSTORE_TAG%"=="-3.11-64" set "NAVSTORE_PYTHON_311=%NAVSTORE_TAG%"
if /i "%NAVSTORE_TAG%"=="-3.11" if not defined NAVSTORE_PYTHON_311 set "NAVSTORE_PYTHON_311=%NAVSTORE_TAG%"
exit /b 0

:probe
rem 42 records a usable Python without SQLCipher and keeps the search going.
%* -c "import sys; sys.version_info >= (3, 11) or sys.exit(1); from private_data import CIPHER_VERSION; sys.exit(0 if CIPHER_VERSION else 42)" >nul 2>&1
if "%errorlevel%"=="0" set "NAVSTORE_PYTHON=%*"
if "%errorlevel%"=="42" if not defined NAVSTORE_FALLBACK set "NAVSTORE_FALLBACK=%*"
exit /b 0
