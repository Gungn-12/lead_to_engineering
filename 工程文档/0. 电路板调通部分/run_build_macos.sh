#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
SDK_DIR="$SCRIPT_DIR/fbb_ws63/src"
LOG_FILE="$SCRIPT_DIR/macos_build_log.txt"
PACKAGE_FILE="$SDK_DIR/output/ws63/fwpkg/ws63-liteos-app/ws63-liteos-app_all.fwpkg"
INSTANCE_NAME="${SMARTMUSCLE_LIMA_INSTANCE:-smartmuscle-ws63}"

if [[ "${SMARTMUSCLE_SKIP_SETUP:-0}" != "1" ]]; then
    "$SCRIPT_DIR/setup_macos_toolchain.sh"
fi

print -- "[SmartMuscle] 开始全量编译 ws63-liteos-app..."
limactl shell "$INSTANCE_NAME" -- bash -lc '
    set -euo pipefail
    sdk="$1"
    log="$2"
    cd "$sdk"
    export PATH="$sdk/tools/bin/compiler/riscv/cc_riscv32_musl_105/cc_riscv32_musl_fp/bin:$PATH"
    python build.py -c ws63-liteos-app -nhso 2>&1 | tee "$log"
' _ "$SDK_DIR" "$LOG_FILE"

if [[ ! -s "$PACKAGE_FILE" ]]; then
    print -u2 -- "[SmartMuscle] 构建命令结束，但未生成固件包：$PACKAGE_FILE"
    exit 1
fi

print -- "[SmartMuscle] 构建成功：$PACKAGE_FILE"
print -- "[SmartMuscle] SHA-256: $(shasum -a 256 "$PACKAGE_FILE" | awk '{print $1}')"
print -- "[SmartMuscle] 完整日志：$LOG_FILE"

