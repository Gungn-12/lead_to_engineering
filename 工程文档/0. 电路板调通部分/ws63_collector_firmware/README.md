# WS63 采集板自定义固件源码与 SDK 补丁

由于上游 HiSpark SDK（`fbb_ws63`）体积约 1.8 GB，本仓库未直接提交完整的第三方 SDK，而是将本项目的全部自定义代码与 SDK 改动提取保存在本目录中。

## 目录内容

- `collector/`：本项目新增的多模态采集板固件源码（`collector.c`、`CMakeLists.txt`、`Kconfig`），原路径为 `fbb_ws63/src/application/samples/peripheral/collector/`。
- `fbb_ws63_custom.patch`：相对于官方 SDK 基线提交的 8 个文件修改补丁（包含外设 CMake/Kconfig、`ws63_liteos_app.config`、`rom_in_one.sh`、`elftodu.py`、`tick_timer.c`、`ws63.config`、`tiot_driver/CMakeLists.txt`）。
- `ads1294_datasheet.pdf`：ADS1294 芯片数据手册。

## 还原与编译步骤

1. 克隆官方 HiSpark `fbb_ws63` SDK 到 `工程文档/0. 电路板调通部分/fbb_ws63`：
   ```bash
   git clone https://gitee.com/HiSpark/fbb_ws63.git "工程文档/0. 电路板调通部分/fbb_ws63"
   ```
   （原开发环境基线提交：`aa8f856`）

2. 应用本目录的补丁并复制 `collector` 源码：
   ```bash
   cd "工程文档/0. 电路板调通部分/fbb_ws63"
   git apply ../ws63_collector_firmware/fbb_ws63_custom.patch
   cp -R ../ws63_collector_firmware/collector src/application/samples/peripheral/
   ```

3. 按照上层目录的 `run_build_macos.sh` / `run_build.bat` 或 [WS63 开发环境搭建、驱动安装与固件烧录指南](../../03_硬件资料与开发指南/WS63_开发环境搭建、驱动安装与固件烧录指南.docx) 进行编译和烧录。
