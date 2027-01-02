@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
if not exist "runtime\python.exe" (
  echo Missing runtime. Extract the entire EduGrade folder first.
  pause
  exit /b 1
)
"runtime\python.exe" -B -X utf8 -u start.py --lab-cloud %*
set "RC=%ERRORLEVEL%"
popd
pause
exit /b %RC%
