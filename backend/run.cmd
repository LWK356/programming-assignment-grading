@echo off
setlocal
pushd "%~dp0.." || exit /b 1
set "PY=backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=runtime\python.exe"
if not exist "%PY%" (
  echo Python not found. Prepare backend\.venv or use the Windows offline package. See backend\README.md.
  popd
  exit /b 1
)
if /i "%~1"=="check" goto check
if /i "%~1"=="student-check" goto student
if /i "%~1"=="student" goto openstudent
if /i "%~1"=="classroom" goto classroom
if /i "%~1"=="classroom-check" goto classroomcheck
if /i "%~1"=="campus" goto campus
if /i "%~1"=="campus-check" goto campuscheck
if /i "%~1"=="test" goto tests
"%PY%" -E -s -B -X utf8 -m backend %*
goto result
:check
"%PY%" -E -s -B -X utf8 -m backend.selfcheck
goto result
:student
"%PY%" -E -s -B -X utf8 -m backend.student.check
goto result
:openstudent
"%PY%" -E -s -B -X utf8 -m backend.student.launch
goto result
:classroom
"%PY%" -E -s -B -X utf8 -m backend.classroom %2 %3 %4 %5 %6 %7 %8 %9
goto result
:classroomcheck
"%PY%" -E -s -B -X utf8 -m backend.classroom.check
goto result
:campus
"%PY%" -E -s -B -X utf8 -m backend.campus %2 %3 %4 %5 %6 %7 %8 %9
goto result
:campuscheck
"%PY%" -E -s -B -X utf8 -m backend.campus.check
goto result
:tests
"%PY%" -E -s -B -X utf8 -m pytest -q backend\tests --tb=short
:result
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
