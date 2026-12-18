@echo off
setlocal
if not exist "%~dp0data\hubei-osm.sqlite" (
    echo Hubei database not found: data\hubei-osm.sqlite
    pause
    exit /b 1
)
call "%~dp0start.cmd" --db "%~dp0data\hubei-osm.sqlite" %*
exit /b %errorlevel%
