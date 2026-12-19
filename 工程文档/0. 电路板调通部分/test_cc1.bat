@echo off
set "PATH=D:\Microsoft VS Code\tools\Windows\cc_riscv32_musl_win\bin;%PATH%"
cd /d %TEMP%
"D:\Microsoft VS Code\tools\Windows\cc_riscv32_musl_win\libexec\gcc\riscv32-linux-musl\7.3.0\cc1.exe" %TEMP%\t.c -o %TEMP%\t.s
echo cc1 exit=%ERRORLEVEL%
