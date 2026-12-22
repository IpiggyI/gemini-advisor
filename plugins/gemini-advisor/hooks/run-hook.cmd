@echo off
setlocal DisableDelayedExpansion
set "ERRORLEVEL="
set "HOOK=%~1"
set "SCRIPT=%~dp0%HOOK%.py"
if "%HOOK%"=="session-start" goto probe
if "%HOOK%"=="judgment-reminder" goto probe
if "%HOOK%"=="receipt-reminder" goto probe
>&2 echo gemini-advisor unknown hook (fail open)
echo {"decision":"allow"}
exit /b 0

:probe
set "PYTHON=py -3"
"%SystemRoot%\System32\where.exe" py.exe >NUL 2>&1 && goto run
set "PYTHON=python"
"%SystemRoot%\System32\where.exe" python.exe >NUL 2>&1 && goto run
set "PYTHON=python3"
"%SystemRoot%\System32\where.exe" python3.exe >NUL 2>&1 && goto run
>&2 echo gemini-advisor %HOOK% skipped: python runtime missing (fail open)
goto fallback

:run
%PYTHON% -X utf8 "%SCRIPT%"
if not errorlevel 1 exit /b 0

:fallback
if "%HOOK%"=="receipt-reminder" (echo {"decision":"allow"}) else echo {}
exit /b 0
