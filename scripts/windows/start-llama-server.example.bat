@echo off
setlocal

rem Beispiel fuer einen Server. Host, Zertifikat und Modellpfad lokal setzen.
rem Dieses Beispiel schreibt keine dauerhafte lokale Logdatei.
set "PROJECT_ROOT=C:\Tools\lokal-llm-dashboard"
set "LLAMA_DIR=C:\AI"
set "DASHBOARD_SYSLOG_HOST=dashboard.example.invalid"
set "TARGET_HOSTNAME=llm-windows-01.example.invalid"
set "SPOOL=%LOCALAPPDATA%\lokal-llm-dashboard\syslog-spool.sqlite3"

set "PYTHONPATH=%PROJECT_ROOT%\src"
py -3.11 -m dashboard.agent ^
  --hostname "%TARGET_HOSTNAME%" ^
  --syslog-host "%DASHBOARD_SYSLOG_HOST%" ^
  --syslog-port 6514 ^
  --spool "%SPOOL%" ^
  -- "%LLAMA_DIR%\llama-server.exe" ^
  --host 127.0.0.1 ^
  --port 9931 ^
  --models-preset "%LLAMA_DIR%\models\presets.ini" ^
  --models-max 1 ^
  --sleep-idle-seconds 10000 ^
  --slot-save-path "%LLAMA_DIR%\cache\slots" ^
  --metrics ^
  --slots ^
  --path "%LLAMA_DIR%\webui"

exit /b %ERRORLEVEL%
