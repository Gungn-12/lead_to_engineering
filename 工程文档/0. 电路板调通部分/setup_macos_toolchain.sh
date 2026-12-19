#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
SDK_DIR="$SCRIPT_DIR/fbb_ws63/src"
INSTANCE_NAME="${SMARTMUSCLE_LIMA_INSTANCE:-smartmuscle-ws63}"

fail() {
    print -u2 -- "[SmartMuscle] $*"
    exit 1
}

[[ "$(uname -s)" == "Darwin" ]] || fail "此脚本仅支持 macOS。"
[[ "$(uname -m)" == "arm64" ]] || fail "当前方案依赖 Apple Silicon 的 Rosetta。"
[[ -d "$SDK_DIR" ]] || fail "未找到 WS63 SDK：$SDK_DIR"

if ! command -v brew >/dev/null 2>&1; then
    fail "未找到 Homebrew，请先安装：https://brew.sh/"
fi

if ! command -v limactl >/dev/null 2>&1; then
    print -- "[SmartMuscle] 安装 Lima..."
    brew install lima
fi

if ! limactl list --format '{{.Name}}' | grep -Fxq "$INSTANCE_NAME"; then
    print -- "[SmartMuscle] 创建 macOS WS63 构建环境：$INSTANCE_NAME"
    limactl start \
        --name="$INSTANCE_NAME" \
        --vm-type=vz \
        --rosetta \
        --mount-writable \
        --cpus=4 \
        --memory=4 \
        --disk=20 \
        --tty=false \
        template:default
else
    STATUS="$(limactl list --format '{{.Name}} {{.Status}}' | awk -v name="$INSTANCE_NAME" '$1 == name { print $2 }')"
    if [[ "$STATUS" != "Running" ]]; then
        print -- "[SmartMuscle] 启动构建环境：$INSTANCE_NAME"
        limactl start --tty=false "$INSTANCE_NAME"
    fi
fi

print -- "[SmartMuscle] 安装/检查 Linux 构建依赖..."
limactl shell "$INSTANCE_NAME" -- bash -lc '
    set -euo pipefail
    sudo dpkg --add-architecture amd64
    sudo env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y \
        cmake \
        make \
        ninja-build \
        python3 \
        python-is-python3 \
        python3-kconfiglib \
        python3-pycparser \
        libc6:amd64 \
        libstdc++6:amd64 \
        zlib1g:amd64 \
        libgmp10:amd64 \
        libmpfr6:amd64 \
        libmpc3:amd64 >/dev/null
'

# SDK 里的 Linux 工具从 ZIP 解压后可能丢失可执行位。
chmod -R u+x \
    "$SDK_DIR/tools/bin/compiler/riscv/cc_riscv32_musl_105/cc_riscv32_musl_fp" \
    "$SDK_DIR/tools/bin/compiler/riscv/cc_riscv32_musl_105/cc_riscv32_musl" \
    "$SDK_DIR/tools/bin/sign_tool"

print -- "[SmartMuscle] 验证 WS63 厂商编译器和签名工具..."
limactl shell "$INSTANCE_NAME" -- bash -lc '
    set -euo pipefail
    sdk="$1"
    "$sdk/tools/bin/compiler/riscv/cc_riscv32_musl_105/cc_riscv32_musl_fp/bin/riscv32-linux-musl-gcc" --version | head -n 1
    sign_output=$("$sdk/tools/bin/sign_tool/sign_tool_pltuni" -h 2>&1 || true)
    printf "%s\n" "$sign_output" | grep -m 1 "Version"
' _ "$SDK_DIR"

print -- "[SmartMuscle] macOS WS63 构建环境已就绪。"

