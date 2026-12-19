@echo off
setlocal DisableDelayedExpansion
set "ERRORLEVEL="
set "HOOK=%~1"
set "BUFFER="
set "SCRIPT=%~dp0%HOOK%.py"
if "%HOOK%"=="session-start" goto probe
if "%HOOK%"=="plan-gate" goto probe
if "%HOOK%"=="edit-gate" goto probe
if "%HOOK%"=="receipt-gate" goto probe
if not "%HOOK%"=="command-gate" goto unknown

if not exist "%SystemRoot%\System32\findstr.exe" goto probe
set "DIR=%TEMP%\gemini-advisor-%RANDOM%-%RANDOM%-%RANDOM%"
mkdir "%DIR%" 2>NUL || goto probe
set "BUFFER=%DIR%\stdin.json"
"%SystemRoot%\System32\findstr.exe" /r "^" >"%BUFFER%"
if not "%ERRORLEVEL%"=="0" (
  if exist "%BUFFER%" del /q "%BUFFER%"
  rmdir "%DIR%"
  set "BUFFER="
  goto probe
)
"%SystemRoot%\System32\findstr.exe" /i /l "run-codex.mjs dispatch.mjs wait-receipt.mjs commit push advisor_review" "%BUFFER%" >NUL
if not "%ERRORLEVEL%"=="1" goto probe
echo {"decision":"allow"}
set "RC=0"
goto cleanup

:probe
set "PYTHON=py -3"
"%SystemRoot%\System32\where.exe" py.exe >NUL 2>&1 && goto run
set "PYTHON=python"
"%SystemRoot%\System32\where.exe" python.exe >NUL 2>&1 && goto run
set "PYTHON=python3"
"%SystemRoot%\System32\where.exe" python3.exe >NUL 2>&1 && goto run
>&2 echo gemini-advisor %HOOK:-= % skipped: python runtime missing (fail open)
if "%HOOK%"=="session-start" (echo {}) else echo {"decision":"allow"}
set "RC=0"
goto cleanup

:run
if defined BUFFER goto buffered
%PYTHON% -X utf8 "%SCRIPT%"
exit /b %ERRORLEVEL%

:buffered
set "GEMINI_ADVISOR_BUFFERED=1"
%PYTHON% -X utf8 "%SCRIPT%" <"%BUFFER%"
set "RC=%ERRORLEVEL%"
:cleanup
if defined BUFFER del /q "%BUFFER%"
if defined BUFFER rmdir "%DIR%"
exit /b %RC%

:unknown
>&2 echo gemini-advisor unknown hook %HOOK% (fail open)
echo {"decision":"allow"}
exit /b 0
