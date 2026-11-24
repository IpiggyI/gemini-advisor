@echo off
setlocal
set "ERRORLEVEL="
set "HOOK=%~1"
if "%HOOK%"=="route-gate" goto route_label
if "%HOOK%"=="receipt-gate" goto receipt_label
>&2 echo gemini-advisor unknown hook %HOOK% (fail open)
echo {"decision":"allow"}
exit /b 0

:route_label
set "LABEL=route gate"
goto probe

:receipt_label
set "LABEL=receipt gate"

:probe
set "SCRIPT=%~dp0%HOOK%.py"

py -3 -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" <NUL >NUL 2>&1
if %ERRORLEVEL% equ 0 goto run_py

python -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" <NUL >NUL 2>&1
if %ERRORLEVEL% equ 0 goto run_python

python3 -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" <NUL >NUL 2>&1
if %ERRORLEVEL% equ 0 goto run_python3

>&2 echo gemini-advisor %LABEL% skipped: python runtime missing (fail open)
echo {"decision":"allow"}
exit /b 0

:run_py
py -3 -X utf8 "%SCRIPT%"
exit /b %ERRORLEVEL%

:run_python
python -X utf8 "%SCRIPT%"
exit /b %ERRORLEVEL%

:run_python3
python3 -X utf8 "%SCRIPT%"
exit /b %ERRORLEVEL%
