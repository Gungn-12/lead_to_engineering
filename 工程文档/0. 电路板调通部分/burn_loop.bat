@echo off
chcp 65001 >nul
if not defined BURN_TOOL_DIR set "BURN_TOOL_DIR=D:\Microsoft VS Code\tools\BurnToolCmd"
if not defined SMARTMUSCLE_COM set "SMARTMUSCLE_COM=COM6"
if not defined SMARTMUSCLE_BAUD set "SMARTMUSCLE_BAUD=115200"
set "PKG=%~dp0fbb_ws63\src\output\ws63\fwpkg\ws63-liteos-app\ws63-liteos-app_all.fwpkg"
set "LOG=%~dp0burn_log.txt"
cd /d "%BURN_TOOL_DIR%"
echo ==== burn loop start %DATE% %TIME% ==== > "%LOG%"
for /L %%i in (1,1,8) do (
  echo. >> "%LOG%"
  echo ==== attempt %%i %TIME% ==== >> "%LOG%"
  BurnToolCmd.exe --burn -n ws63 -m serial %SMARTMUSCLE_COM% %SMARTMUSCLE_BAUD% 1 0 -f "%PKG%" -re 0 -c 0 >> "%LOG%" 2>&1
  findstr /C:"Burned successfully" "%LOG%" >nul && goto :done
)
:done
echo ==== burn loop end %TIME% ==== >> "%LOG%"
