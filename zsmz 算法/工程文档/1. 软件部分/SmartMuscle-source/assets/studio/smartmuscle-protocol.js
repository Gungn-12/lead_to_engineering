'use strict';
(function (root) {
  const PREFIX = 'SMB1:';
  const HEADER_BYTES = 48;
  const CRC_BYTES = 2;
  const FLAG_EMG = 1;
  const FLAG_IMU = 2;
  const FLAG_FLEX = 4;
  const FLAG_MAG = 8;

  function crc16Ccitt(bytes, end = bytes.length) {
    let crc = 0xffff;
    for (let i = 0; i < end; i += 1) {
      crc ^= bytes[i] << 8;
      for (let bit = 0; bit < 8; bit += 1) crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
    }
    return crc;
  }

  function fromBase64(text) {
    if (typeof atob === 'function') {
      const binary = atob(text);
      return Uint8Array.from(binary, c => c.charCodeAt(0));
    }
    if (typeof Buffer !== 'undefined') return Uint8Array.from(Buffer.from(text, 'base64'));
    throw Error('当前运行环境不支持 Base64 解码');
  }

  function u64le(view, offset) {
    const low = view.getUint32(offset, true);
    const high = view.getUint32(offset + 4, true);
    const value = high * 0x100000000 + low;
    if (!Number.isSafeInteger(value)) throw Error('板端时间戳超出 JavaScript 安全整数范围');
    return value;
  }

  function decodeLine(text) {
    if (!text.startsWith(PREFIX)) return null;
    const bytes = fromBase64(text.slice(PREFIX.length).trim());
    if (bytes.length < HEADER_BYTES + CRC_BYTES) throw Error('SMB1 数据包过短');
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const version = view.getUint8(0);
    if (version !== 1) throw Error('不支持的 SMB 版本 ' + version);
    const flags = view.getUint8(1);
    const emgCount = view.getUint16(2, true);
    const imuCount = view.getUint16(4, true);
    const flexCount = view.getUint16(6, true);
    const emgFs = view.getUint16(8, true);
    const imuFs = view.getUint16(10, true);
    const flexFs = view.getUint16(12, true);
    const emgSeq = view.getUint32(16, true);
    const imuSeq = view.getUint32(20, true);
    const flexSeq = view.getUint32(24, true);
    const t0Us = u64le(view, 28);
    const imuAxes = flags & FLAG_MAG ? 9 : 6;
    const expectedLength = HEADER_BYTES + emgCount * 4 + imuCount * imuAxes * 2 + flexCount * 4 + CRC_BYTES;
    if (bytes.length !== expectedLength) throw Error(`SMB1 长度不符：实际 ${bytes.length}，应为 ${expectedLength}`);
    if (emgCount > 1000 || imuCount > 1000 || flexCount > 1000) throw Error('SMB1 样本数超出上限');
    if ((emgCount && !(flags & FLAG_EMG)) || (imuCount && !(flags & FLAG_IMU)) || (flexCount && !(flags & FLAG_FLEX))) throw Error('SMB1 通道标志与样本数不一致');
    const storedCrc = view.getUint16(bytes.length - CRC_BYTES, true);
    const calculatedCrc = crc16Ccitt(bytes, bytes.length - CRC_BYTES);
    if (storedCrc !== calculatedCrc) throw Error(`SMB1 CRC 错误：${storedCrc.toString(16)} != ${calculatedCrc.toString(16)}`);

    let offset = HEADER_BYTES;
    const packets = [];
    if (emgCount) {
      if (!emgFs) throw Error('SMB1 EMG 采样率为 0');
      const samples = [];
      for (let i = 0; i < emgCount; i += 1, offset += 4) samples.push(view.getInt32(offset, true) * 400000 / 8388607);
      packets.push({ type: 'samples', stream: 'emg', seq: emgSeq, t0_ms: t0Us / 1000, fs_hz: emgFs, samples });
    }
    if (imuCount) {
      if (!imuFs) throw Error('SMB1 IMU 采样率为 0');
      const samples = [];
      for (let i = 0; i < imuCount; i += 1) {
        const raw = [];
        for (let axis = 0; axis < imuAxes; axis += 1, offset += 2) raw.push(view.getInt16(offset, true));
        const sample = [
          raw[0] * 9.80665 / 16384,
          raw[1] * 9.80665 / 16384,
          raw[2] * 9.80665 / 16384,
          raw[3] * Math.PI / (131 * 180),
          raw[4] * Math.PI / (131 * 180),
          raw[5] * Math.PI / (131 * 180)
        ];
        if (imuAxes === 9) sample.push(raw[6] * 0.15, raw[7] * 0.15, raw[8] * 0.15);
        samples.push(sample);
      }
      packets.push({ type: 'samples', stream: 'imu', seq: imuSeq, t0_ms: t0Us / 1000, fs_hz: imuFs, samples });
    }
    if (flexCount) {
      if (!flexFs) throw Error('SMB1 柔性通道采样率为 0');
      const samples = [];
      for (let i = 0; i < flexCount; i += 1, offset += 4) samples.push(view.getInt32(offset, true));
      packets.push({ type: 'samples', stream: 'flex', seq: flexSeq, t0_ms: t0Us / 1000, fs_hz: flexFs, samples });
    }
    if (offset !== bytes.length - CRC_BYTES) throw Error('SMB1 载荷解码长度异常');
    return {
      packets,
      diagnostics: {
        protocol: 'SMB1',
        spiErrors: view.getUint32(36, true),
        imuErrors: view.getUint32(40, true),
        droppedBlocks: view.getUint32(44, true),
        emgSeq,
        imuSeq,
        flexSeq,
        t0Us,
        imuAxes
      }
    };
  }

  function isDiagnosticLine(text) {
    return /^(\[(?:COLLECTOR|DEBUG-[^\]]+|RADAR_LOG)\]|APP\||xo update temp:|Flash Init|\[SYS )/.test(text.trim());
  }

  function decodeStoredLine(text) {
    text = text.trim();
    if (!text || text.startsWith('PONG')) return null;
    const block = decodeLine(text); // Preserve CRC rejection for recorded SMB1.
    if (block) return block.packets;
    // Firmware text can be interleaved with packets in exported raw chunks.
    if (isDiagnosticLine(text)) return null;
    return JSON.parse(text);
  }

  const api = { PREFIX, HEADER_BYTES, CRC_BYTES, crc16Ccitt, decodeLine, decodeStoredLine, isDiagnosticLine };
  root.SmartMuscleProtocol = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window);
