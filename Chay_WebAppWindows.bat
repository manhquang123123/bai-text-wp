@echo off
chcp 65001 >nul
title Bai text + WordPress
cd /d "%~dp0"

if not exist app\webapp.py (
  echo Khong thay file app\webapp.py. File .bat nay phai nam o thu muc goc
  echo cua tool, canh thu muc app.
  echo.
  pause
  exit /b 1
)

rem ---- Tim Python 3.10+; chua co thi tu cai (khong can cai tay) ----
set "PYCMD="
call :find_python
if not defined PYCMD call :install_python
if not defined PYCMD (
  echo.
  echo Khong cai duoc Python 3. Tu cai tay: https://www.python.org/downloads/
  echo roi chay lai file .bat nay.
  echo.
  pause
  exit /b 1
)
call :find_python
if not defined PYCMD (
  echo.
  echo Cai xong nhung khong chay duoc Python. Khoi dong lai may roi chay lai.
  echo.
  pause
  exit /b 1
)

if not exist app\check_deps.py (
  echo Thieu file check_deps.py - patch kiem tra thu vien chua duoc
  echo giai nen dung vao thu muc nay. Giai nen lai file zip len
  echo thu muc PostWP_FB roi chay lai file .bat nay.
  echo.
  pause
  exit /b 1
)

:start
echo Kiem tra thu vien Python...
"%PYCMD%" app\check_deps.py
if errorlevel 1 (
  echo.
  echo Khong du thu vien de chay tool. Xem loi o tren.
  echo Cai tay bang: "%PYCMD%" -m pip install -r app\requirements.txt
  echo.
  pause
  exit /b 1
)
echo.

echo Dang mo web app - http://127.0.0.1:5250 ...
echo Giu cua so nay mo de worker chay. Bam Ctrl+C de tat.
echo.
"%PYCMD%" app\webapp.py
if errorlevel 3 if not errorlevel 4 (
  echo.
  echo Vua cap nhat xong, dang mo lai...
  goto start
)

echo.
echo Web app da dung - hoac gap loi o tren.
pause
exit /b 0

rem ============================================================
rem  Tim Python 3.10+ dung duoc. Thu theo thu tu: lenh py,
rem  lenh python, ban Python 3.12 cai san (ca nhan / tat ca user).
rem  Dat PYCMD neu tim thay, khong thi de trong.
rem ============================================================
:find_python
py -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PYCMD=py"
  exit /b 0
)
python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PYCMD=python"
  exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 (
    set "PYCMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    exit /b 0
  )
)
if exist "%ProgramFiles%\Python312\python.exe" (
  "%ProgramFiles%\Python312\python.exe" -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
  if not errorlevel 1 (
    set "PYCMD=%ProgramFiles%\Python312\python.exe"
    exit /b 0
  )
)
exit /b 1

rem ============================================================
rem  Tu cai Python 3.12 khi may chua co. Thu winget truoc (nhanh
rem  neu may co san), hong thi tai bo cai chinh thuc tu python.org
rem  roi cai lang cho tai khoan hien tai (khong can quyen admin).
rem  Tai co gioi han thoi gian, cai xong thi xoa file cai.
rem ============================================================
:install_python
echo Khong tim thay Python 3.10+ - dang tu cai Python 3.12, doi vai phut...
echo.
where winget >nul 2>&1
if not errorlevel 1 (
  echo Thu cai bang winget...
  winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements --silent >nul 2>&1
  call :find_python
  if defined PYCMD exit /b 0
  echo Winget cai khong duoc, chuyen sang tai truc tiep...
)
set "PYVER=3.12.8"
if /i "%PROCESSOR_ARCHITECTURE%"=="x86" (
  set "PYSETUP=python-%PYVER%.exe"
) else (
  set "PYSETUP=python-%PYVER%-amd64.exe"
)
set "PYURL=https://www.python.org/ftp/python/%PYVER%/%PYSETUP%"
set "PYFILE=%TEMP%\%PYSETUP%"
del "%PYFILE%" >nul 2>&1
echo Dang tai Python %PYVER% tu python.org ...
curl.exe -L --fail --max-time 600 -o "%PYFILE%" "%PYURL%" >nul 2>&1
if errorlevel 1 (
  del "%PYFILE%" >nul 2>&1
  echo curl tai khong duoc, thu bang PowerShell...
  powershell -NoProfile -Command "Invoke-WebRequest -Uri '%PYURL%' -OutFile '%PYFILE%' -TimeoutSec 600" >nul 2>&1
)
if not exist "%PYFILE%" (
  echo Khong tai duoc file cai Python. Kiem tra mang roi chay lai.
  exit /b 1
)
echo Dang cai Python %PYVER% (khong can quyen admin, doi 1-2 phut)...
"%PYFILE%" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0
if errorlevel 1 (
  echo Cai Python loi.
  del "%PYFILE%" >nul 2>&1
  exit /b 1
)
del "%PYFILE%" >nul 2>&1
call :find_python
if defined PYCMD (
  echo Cai xong Python 3.12.
  exit /b 0
)
exit /b 1
