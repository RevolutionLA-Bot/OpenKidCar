@echo off
REM ============================================================
REM 一键启动：数字孪生双端（8000/8001）+ 小智桥接（8010）
REM
REM 真车部署必须设置 OPENKIDCAR_PASSWORD，否则拒绝启动
REM   （家长端监听 0.0.0.0:8001，无密码等于把载人车的远程急刹/换档开放给整个局域网）
REM 本机开发可显式加 --dev 放行（等价于 twin_server.py --dev-allow-no-password）
REM
REM 用法：
REM   set OPENKIDCAR_PASSWORD=你的密码  &&  scripts\start_xiaozhi.bat
REM   scripts\start_xiaozhi.bat --dev
REM ============================================================
setlocal
cd /d %~dp0..

set "DEV_FLAG="
if /I "%~1"=="--dev" set "DEV_FLAG=--dev-allow-no-password"

if not exist ".venv\Scripts\python.exe" (
  echo [错误] 未找到 .venv\Scripts\python.exe
  echo        请先在 software\raspberry_pi 建虚拟环境并安装 requirements.txt
  exit /b 1
)

if "%OPENKIDCAR_PASSWORD%"=="" if "%DEV_FLAG%"=="" (
  echo [错误] 未设置 OPENKIDCAR_PASSWORD，拒绝启动。
  echo        真车部署： set OPENKIDCAR_PASSWORD=你的密码
  echo        本机开发： scripts\start_xiaozhi.bat --dev
  exit /b 1
)

REM ---- [1/2] 小智桥接：py-xiaozhi 未部署时明确跳过；启动了就必须真的监听 8010 ----
set "BRIDGE_PY=py-xiaozhi\.venv\Scripts\python.exe"
if not exist "%BRIDGE_PY%" (
  echo [1/2] 跳过小智桥接：未找到 %BRIDGE_PY% ^(py-xiaozhi 未部署^)
) else (
  echo [1/2] 启动小智桥接 ^(8010^)...
  start "小智桥接" "%BRIDGE_PY%" digital_twin\backend\xiaozhi_bridge.py 8010
  call :wait_port 8010 10
  if errorlevel 1 (
    echo [错误] 小智桥接未在 10 秒内监听 8010，中止启动^(不继续跑数字孪生^)。
    exit /b 1
  )
  echo [1/2] 小智桥接已就绪 ^(8010^)
)

echo [2/2] 启动数字孪生 ^(8000/8001^)...
.venv\Scripts\python.exe digital_twin\backend\twin_server.py 8000 8001 %DEV_FLAG%
exit /b %errorlevel%

:wait_port
REM %1=端口 %2=超时秒数；端口进入 LISTENING 返回 0，超时返回 1
set /a _tries=0
:wait_loop
timeout /t 1 /nobreak >nul
netstat -ano | findstr /C:":%~1" | findstr /C:"LISTENING" >nul
if not errorlevel 1 exit /b 0
set /a _tries+=1
if %_tries% lss %~2 goto wait_loop
exit /b 1
