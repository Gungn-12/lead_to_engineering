@echo off
chcp 65001 >nul
set "SRC=%~dp0fbb_ws63\src"
if not defined VSCODE_TOOLS set "VSCODE_TOOLS=D:\Microsoft VS Code\tools"
set "PATH=%VSCODE_TOOLS%\python;%VSCODE_TOOLS%\python\Scripts;%VSCODE_TOOLS%\Windows\ninja;%SRC%\tools\bin\compiler\riscv\cc_riscv32_musl_105\cc_riscv32_musl_win\bin;%SRC%\tools\bin\compiler\riscv\cc_riscv32_musl_105\cc_riscv32_musl_fp_win\bin;%PATH%"
cd /d "%SRC%"
python build.py -c ws63-liteos-app -nhso > build_log.txt 2>&1
echo BUILD_EXIT=%ERRORLEVEL% >> build_log.txt
