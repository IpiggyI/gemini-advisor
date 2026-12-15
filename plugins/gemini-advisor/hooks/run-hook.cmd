@echo off
setlocal
set "ERRORLEVEL="
set "HOOK=%~1"
set "IS_SESSION=0"
if "%HOOK%"=="session-start" goto session_label
if "%HOOK%"=="plan-gate" goto plan_label
if "%HOOK%"=="edit-gate" goto edit_label
if "%HOOK%"=="read-gate" goto read_label
if "%HOOK%"=="command-gate" goto command_label
if "%HOOK%"=="receipt-gate" goto receipt_label
>&2 echo gemini-advisor unknown hook %HOOK% (fail open)
echo {"decision":"allow"}
exit /b 0

:session_label
set "LABEL=session start"
set "IS_SESSION=1"
goto probe

:plan_label
set "LABEL=plan gate"
goto probe

:edit_label
set "LABEL=edit gate"
goto probe

:read_label
set "LABEL=read gate"
goto probe

:command_label
set "LABEL=command gate"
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
if "%IS_SESSION%"=="1" (
  echo {}
) else (
  echo {"decision":"allow"}
)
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
