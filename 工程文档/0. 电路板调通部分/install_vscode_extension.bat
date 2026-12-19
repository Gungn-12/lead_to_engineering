@echo off
chcp 65001 >nul
setlocal

:: ==========================================
:: VSCode 文件自动下载和安装脚本
:: ==========================================

echo ========================================
echo VSCode 文件自动下载和安装脚本
echo ========================================
echo.

:: ==========================================
:: 配置区域 - 请修改以下参数
:: ==========================================

:: 下载链接（请替换为实际的下载链接） https://www.python.org/ftp/python/3.11.4/python-3.11.4-embed-amd64.zip
set "DOWNLOAD_URL=https://hispark-obs.obs.cn-east-3.myhuaweicloud.com/HiSparkStudioTools.zip"

:: 临时下载目录
set "TEMP_DIR=%TEMP%\vscode_install"

:: 下载的文件名（自动从URL提取，或手动指定）
set "DOWNLOAD_FILE=HiSparkStudioTools.zip"

:: ==========================================
:: 步骤 1: 查找 VSCode 安装路径
:: ==========================================

echo [步骤 1/3] 正在查找 VSCode 安装路径...

call :find_vscode
if errorlevel 1 (
    echo.
    echo [错误] 未找到 VSCode 安装路径！
    echo 请确保已安装 Visual Studio Code。
    echo.
    pause
    exit /b 1
)

echo VSCode 路径: %VSCODE_PATH%
echo.

:: ==========================================
:: 步骤 2: 下载文件
:: ==========================================

echo [步骤 2/3] 正在下载文件...

:: 创建临时目录
if not exist "%TEMP_DIR%" mkdir "%TEMP_DIR%"

set "DOWNLOAD_PATH=%TEMP_DIR%\%DOWNLOAD_FILE%"

echo 下载URL: %DOWNLOAD_URL%
echo 保存路径: %DOWNLOAD_PATH%
echo.

:: 使用 PowerShell 下载文件（使用 WebClient，支持代理环境）
powershell -Command "& {try { (New-Object System.Net.WebClient).DownloadFile('%DOWNLOAD_URL%', '%DOWNLOAD_PATH%'); Write-Host '下载完成！' -ForegroundColor Green } catch { Write-Host '下载失败: ' $_.Exception.Message -ForegroundColor Red; exit 1 }}"

if errorlevel 1 (
    echo.
    echo [错误] 文件下载失败！
    echo 请检查：
    echo 1. 下载链接是否正确
    echo 2. 网络连接是否正常
    echo 3. 是否有权限访问该链接
    echo.
    pause
    exit /b 1
)

:: 检查文件是否存在
if not exist "%DOWNLOAD_PATH%" (
    echo.
    echo [错误] 下载的文件不存在！
    echo.
    pause
    exit /b 1
)

echo 文件已下载到: %DOWNLOAD_PATH%
echo.

:: ==========================================
:: 步骤 3: 解压文件到 VSCode 路径
:: ==========================================

echo [步骤 3/3] 正在解压文件到 VSCode 目录...

call :extract_file
if errorlevel 1 (
    echo.
    echo [错误] 文件解压失败！
    echo 请检查：
    echo 1. 文件是否完整
    echo 2. 是否有写入权限
    echo 3. 文件格式是否正确
    echo.
    echo 下载的文件保存在: %DOWNLOAD_PATH%
    echo 您可以手动解压到: %VSCODE_PATH%
    echo.
    pause
    exit /b 1
)

echo.
echo 文件已成功解压到: %VSCODE_PATH%
echo.

:: ==========================================
:: 步骤 4: 清理临时文件
:: ==========================================

echo [清理] 正在删除临时文件...
del /f /q "%DOWNLOAD_PATH%" >nul 2>&1
if exist "%TEMP_DIR%" rd /s /q "%TEMP_DIR%" >nul 2>&1
echo 临时文件已清理。
echo.

:: ==========================================
:: 完成
:: ==========================================

echo ========================================
echo 安装完成！
echo ========================================
echo.
echo VSCode 路径: %VSCODE_PATH%
echo.
echo 您可能需要重启 VSCode 以使更改生效。
echo.

pause
goto :eof

:: ==========================================
:: 子程序: 查找 VSCode 安装路径
:: ==========================================
:find_vscode
setlocal enabledelayedexpansion
set "VSCODE_PATH_LOCAL="

:: 方法1: 检查用户级安装路径
if exist "%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" (
    set "VSCODE_PATH_LOCAL=%LOCALAPPDATA%\Programs\Microsoft VS Code"
    echo 找到 VSCode [用户级安装]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

:: 方法2: 检查系统级安装路径
if exist "%PROGRAMFILES%\Microsoft VS Code\Code.exe" (
    set "VSCODE_PATH_LOCAL=%PROGRAMFILES%\Microsoft VS Code"
    echo 找到 VSCode [系统级安装]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

:: 方法3: 检查32位程序路径
if exist "%PROGRAMFILES(X86)%\Microsoft VS Code\Code.exe" (
    set "VSCODE_PATH_LOCAL=%PROGRAMFILES(X86)%\Microsoft VS Code"
    echo 找到 VSCode [32位安装]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

:: 方法4: 使用 where 命令查找
for /f "tokens=*" %%i in ('where code.exe 2^>nul') do (
    set "CODE_EXE_PATH=%%i"
    for %%a in ("!CODE_EXE_PATH!") do set "VSCODE_PATH_LOCAL=%%~dpa"
    set "VSCODE_PATH_LOCAL=!VSCODE_PATH_LOCAL:~0,-1!"
    echo 找到 VSCode [通过PATH]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

:: 方法5: 通过注册表查找
for /f "tokens=2*" %%a in ('reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{771FD6B0-FA20-440A-A002-3B3BAC16DC50}_is1" /v "InstallLocation" 2^>nul ^| find "InstallLocation"') do (
    set "VSCODE_PATH_LOCAL=%%b"
    echo 找到 VSCode [注册表-用户]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

for /f "tokens=2*" %%a in ('reg query "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\{EA457B21-F73E-494C-ACAB-524FDE069978}_is1" /v "InstallLocation" 2^>nul ^| find "InstallLocation"') do (
    set "VSCODE_PATH_LOCAL=%%b"
    echo 找到 VSCode [注册表-系统]: !VSCODE_PATH_LOCAL!
    goto :found_vscode_local
)

:: 未找到 VSCode
endlocal
exit /b 1

:found_vscode_local
endlocal & set "VSCODE_PATH=%VSCODE_PATH_LOCAL%"
exit /b 0

:: ==========================================
:: 子程序: 解压文件
:: ==========================================
:extract_file
setlocal enabledelayedexpansion

:: 检测文件类型并解压
echo 目标路径: %VSCODE_PATH%
echo.

:: 获取文件扩展名
for %%i in ("%DOWNLOAD_PATH%") do set "FILE_EXT=%%~xi"

if /i "!FILE_EXT!"==".zip" (
    echo 检测到 ZIP 文件，使用 PowerShell 解压...
    powershell -Command "& {try { Expand-Archive -Path '%DOWNLOAD_PATH%' -DestinationPath '%VSCODE_PATH%' -Force; Write-Host '解压完成！' -ForegroundColor Green } catch { Write-Host '解压失败: ' $_.Exception.Message -ForegroundColor Red; exit 1 }}"
    if errorlevel 1 endlocal & exit /b 1
) else if /i "!FILE_EXT!"==".tar" (
    echo 检测到 TAR 文件，使用 tar 命令解压...
    tar -xf "%DOWNLOAD_PATH%" -C "%VSCODE_PATH%"
    if errorlevel 1 endlocal & exit /b 1
) else if /i "!FILE_EXT!"==".gz" (
    echo 检测到 GZ 文件，使用 tar 命令解压...
    tar -xzf "%DOWNLOAD_PATH%" -C "%VSCODE_PATH%"
    if errorlevel 1 endlocal & exit /b 1
) else if /i "!FILE_EXT!"==".7z" (
    echo 检测到 7Z 文件...
    where 7z >nul 2>&1
    if errorlevel 1 (
        echo [警告] 未找到 7z 命令，请安装 7-Zip 或使用其他格式。
        echo 尝试使用 PowerShell 解压...
        powershell -Command "& {try { Expand-Archive -Path '%DOWNLOAD_PATH%' -DestinationPath '%VSCODE_PATH%' -Force; Write-Host '解压完成！' -ForegroundColor Green } catch { Write-Host '解压失败: ' $_.Exception.Message -ForegroundColor Red; exit 1 }}"
        if errorlevel 1 endlocal & exit /b 1
    ) else (
        7z x "%DOWNLOAD_PATH%" -o"%VSCODE_PATH%" -y
        if errorlevel 1 endlocal & exit /b 1
    )
) else (
    echo [警告] 未识别的文件类型: !FILE_EXT!
    echo 尝试作为 ZIP 文件解压...
    powershell -Command "& {try { Expand-Archive -Path '%DOWNLOAD_PATH%' -DestinationPath '%VSCODE_PATH%' -Force; Write-Host '解压完成！' -ForegroundColor Green } catch { Write-Host '解压失败: ' $_.Exception.Message -ForegroundColor Red; exit 1 }}"
    if errorlevel 1 endlocal & exit /b 1
)

endlocal
exit /b 0
