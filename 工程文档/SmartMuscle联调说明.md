# SmartMuscle 固件与应用联调说明

> 实板状态以 `0. 电路板调通部分/烧录调试状态_20261119.md` 的最新记录为准。2026-11-19 10:09–10:19 的 600 秒测试：7504 个 SMB1 包，九轴降级、CRC、序号跳变、重启和应用时间缺口均为零；推算 EMG/IMU/CH4 输出率 500.19/100.04/50.02 Hz。柔性传感器此前未接，CH4 只是原始 ADC 码流，不能算三类传感器功能验收。标定、人体流程、无线和多端验收仍未完成。

## 当前数据链路设计

WS63 `collector` 以同一板端时钟采集并通过 115200 bit/s USB 串口发送 SMB1 批量包：

- ADS1294 CH1：500 Hz EMG，24 位原始码。
- ICM-20948：100 Hz 加速度与角速度；AK09916 可用时附带 100 Hz 三轴磁场，不可用时自动降级为六轴。
- ADS1294 CH4：50 Hz 柔性形变原始码。
- 每块 80 ms，带各通道首序号、板端时间戳、CRC16、SPI/IMU/丢块累计计数。
- 采集与串口输出分属高、低优先级任务，避免串口发送阻塞 500 Hz DRDY 采样。

应用端已接入该协议，并复用原有四步实验流程、实时质量监控、动作分段/计数、特征分析、分级提示、报告、原始数据归档与历史重放功能。

## 1. 在 macOS 编译固件

工程已提供 Apple Silicon macOS 构建链。它由 macOS 脚本自动管理 Lima VZ/Rosetta 轻量 Linux 环境，在原工程目录中调用 SDK 自带的 x86_64 Linux RISC-V 编译器和签名工具。这样生成的包仍经过原厂签名/打包流程。

首次和以后编译都可直接执行：

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/工程文档/0. 电路板调通部分"
./run_build_macos.sh
```

首次会通过 Homebrew 安装 Lima，并创建名为 `smartmuscle-ws63` 的构建环境；后续会复用它。如只需准备/检查环境，执行：

```bash
./setup_macos_toolchain.sh
```

构建日志保存为 `macos_build_log.txt`，可烧录包位于：

```text
fbb_ws63/src/output/ws63/fwpkg/ws63-liteos-app/ws63-liteos-app_all.fwpkg
```

不再编译时可停止虚拟环境以释放内存：

```bash
limactl stop smartmuscle-ws63
```

## 2. Windows 备用编译方式

如需在 Windows 上构建，把整个 `0. 电路板调通部分` 目录放在 Windows 电脑后执行：

```bat
run_build.bat
```

脚本使用自身所在目录定位源码，不再依赖固定工程路径。若 VS Code 工具不在 `D:\Microsoft VS Code\tools`，先设置：

```bat
set VSCODE_TOOLS=实际工具目录
run_build.bat
```

构建成功后确认以下文件的修改时间是本次构建时间：

```text
fbb_ws63\src\output\ws63\fwpkg\ws63-liteos-app\ws63-liteos-app_all.fwpkg
```

## 3. 烧录

确认设备管理器中的串口号。默认脚本使用 COM6；不同时先设置环境变量：

```bat
set SMARTMUSCLE_COM=COM6
burn_loop.bat
```

烧录工具不在默认目录时可另设 `BURN_TOOL_DIR`。结果写入同目录的 `burn_log.txt`，必须出现 `Burned successfully`。

## 4. 启动应用

在 macOS、Windows 或 Linux 进入 `SmartMuscle-source`：

```bash
npm test
npm start
```

用 Chrome 或 Edge 打开 `http://127.0.0.1:8765/`，进入“设备与标定 → USB 串口”，选择电路板串口，波特率 115200。不要直接双击 HTML，因为 Web Serial 需要 localhost 或 HTTPS。

## 5. 首次联调验收

1. 固件日志应出现 ADS1294 ID `0x90`、ICM-20948 ID `0xea`；九轴可用时还应出现 AK09916 ID `0x09`。
2. 应用“链路统计”应显示协议 `SMB1`，CRC/解析错误保持为 0，SPI/IMU 错误和丢块不持续增长。
3. 静置 30 秒：EMG、IMU、柔性样本数持续增长；转动臂带时 IMU 曲线变化；按压柔性传感器时 CH4 变化。
4. 完成静息标定、训练记录、恢复记录和 RPE，随后生成报告并从历史记录重新打开。
5. 连续真实记录至少 10 分钟，确认没有超过 1 秒的数据缺口；逐块检查三路有效性，六轴降级不算九轴通过。如有缺口，导出原始日志并结合包内累计错误定位。

## 6. 尚需实物标定的项目

- 柔性通道按开题报告风险表采用加载/卸载标定，目标是相对形变，不强制输出绝对毫米或整圈围度。首阶段保留 ADC 原始码，在接线与有效响应确认后，以自然长度或本场静息状态建立参考，验证重复拉伸、保持、释放的方向、幅度、回零、漂移与迟滞；可报告“相对原始读数变化”或注明参考定义的无量纲响应，不能直接称为电阻变化率、长度变化率或围度变化率。
- 若需要报告 ΔL/L0、毫米或围度，再增加参考长度/佩戴几何的映射标定。此前“参考尺至少 3 点”是具体实施建议，不是开题报告对所有柔性通道验证的前置要求。精确欧姆值也不是首轮相对响应检查的必需条件，但未知 G/V 接点、激励/调理方式和输入范围仍须核实。
- EMG 电极位置、增益与静息基线需要按受试者重新确认。
- 磁力计应在最终结构和佩戴位置完成硬铁/软铁校准；当前实现传输的是 μT 原始换算值。
- BLE 与 Wi-Fi 入口保留在应用中；USB 已能收到部分通道的数据，但完整三路链路、无线和 Windows/Android 仍须分别验收。
