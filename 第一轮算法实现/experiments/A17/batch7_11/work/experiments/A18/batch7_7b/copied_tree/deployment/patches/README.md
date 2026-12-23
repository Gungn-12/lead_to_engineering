# A17 7B · 面向原 App（W）的未应用接线补丁

**状态：UNAPPLIED / 仅提案。未修改 W、未执行 W 的脚本、未在 W 构建或安装。**
本目录的补丁面向 `工程文档/1. 软件部分/SmartMuscle-source/`，仅用于 A00/7C 评审；
7B 的可运行交付在 `deployment/src`（Node ESM 独立适配层），不依赖本补丁。

## 文件

- `w_shadow_wiring.proposed.patch`：统一 diff（相对于 W 根）。三处：
  1. `assets/studio/index.src.html`：在 `capture-workflow.js` 后加
     `<script src="a17-shadow-bridge.js"></script>`（最后加载，不改原有脚本顺序）。
  2. `assets/studio/transport.js`：在 `const block=SmartMuscleProtocol?.decodeLine(text);`
     之后加一个 **try/catch 保护的、可选的** `window.A17ShadowBridge?.onDecodedLine(text, block)`
     调用；默认桥不存在时零影响，不进入 `Session.add`/计数/提示路径。
  3. 新增 `assets/studio/a17-shadow-bridge.js`：默认 `enabled:false` 的**空操作桥**；
     只有宿主明确提供 `window.A17Shadow.pushLine(text, block)` 时才转发一行。

## 为什么只是提案

- 7B 的 JS 适配器是 Node ESM（`deployment/src/*.mjs`，`node:crypto/fs` 等），
  还没有浏览器/WebView 打包产物；本补丁只指出**接线点**，没有假装它现在能在页面运行。
- 桥默认关闭，且只读：`ShadowSession` 只在内存里维护 `IngestState`/`DetectorState`，
  **不写 A09 账本、不写计数、不发提示、不发声**。不读取/连接摄像头或设备。
- 未实现显式接管/回退（7C）与 A16 提示链（7C）。不得把本补丁当作“已接管”依据。
- W 的真实 `engine.js` 20°/800 ms、`camera.js` 145° 过滤仍在原处，本补丁不修改它们，
  也没有宣称已接通新检测链。

## 只读试算（没有 apply）

已从仓库根用下列命令做 **dry-run**（exit 0，未写 W）：

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering"
git apply --check --verbose \
  --directory="工程文档/1. 软件部分/SmartMuscle-source" \
  "第一轮算法实现/deployment/patches/w_shadow_wiring.proposed.patch"
```

回滚：尚未应用，无需回滚；若将来评审后应用，回滚即 `git apply -R` 同一补丁并删新增桥文件。

## 接线说明（给未来评审/7C）

1. W 的实际加载顺序已在 `docs/modules/A17.md` §2 记录（`index.src.html` 的 script src 列表）。
   SMB1 解码入口：`transport.js` 的 `line()` 里 `SmartMuscleProtocol.decodeLine(text)`（W 第 61 行）。
   本提案的钩子就在这行之后；**不改** `Session.add` / `Muscle.packet` 的原路径。
2. 7B 独立适配层入口：
   `loadModel("models/bundles/a08_causal_streaming_emg_imu")` →
   `configureShadowRuntime({model, sessionId, sourceIds})` →
   `processBlock(line, {arrivalMs})` → `finalizeSet()`。
   处理链：`decodeLine` → `IngestState.pushBlock` → `DetectorState.pushIngest` →
   read-only `boxes` / `candidates`（含 `available_at_ms`/`onset_available_at_ms`）。
3. 不把 W `Session` 的旧 `reps`/计数当成新出口；A09/A16 等价出口留给后续接线（7C）。
   未来接管只允许走 A09/A16 等价出口，旧会话仍应可读取；本轮不开放。
