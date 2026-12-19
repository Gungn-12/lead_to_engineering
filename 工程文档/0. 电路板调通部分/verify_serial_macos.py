"""Capture a bounded hardware run and validate every SMB1 block on the host."""
import argparse
import base64
import datetime
import pathlib
import os
import struct
import time
try:
    import serial
except ModuleNotFoundError:
    serial = None
from serial_compat import SerialPort

HEADER_BYTES = 48
CRC_BYTES = 2
FLAG_IMU = 0x02
FLAG_MAG = 0x08


def crc16_ccitt(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def decode_smb1(line):
    data = base64.b64decode(line[5:].strip(), validate=True)
    if len(data) < HEADER_BYTES + CRC_BYTES:
        raise ValueError('SMB1 packet too short')
    version, flags = struct.unpack_from('<BB', data, 0)
    emg_count, imu_count, flex_count, emg_fs, imu_fs, flex_fs = struct.unpack_from('<6H', data, 2)
    emg_seq, imu_seq, flex_seq = struct.unpack_from('<3I', data, 16)
    t0_us, = struct.unpack_from('<Q', data, 28)
    spi_errors, imu_errors, dropped_blocks = struct.unpack_from('<3I', data, 36)
    if version != 1:
        raise ValueError(f'unsupported SMB version {version}')
    axes = 9 if flags & FLAG_MAG else 6
    expected = HEADER_BYTES + emg_count * 4 + imu_count * axes * 2 + flex_count * 4 + CRC_BYTES
    if len(data) != expected:
        raise ValueError(f'SMB1 length {len(data)} != {expected}')
    stored_crc, = struct.unpack_from('<H', data, len(data) - CRC_BYTES)
    calculated_crc = crc16_ccitt(data[:-CRC_BYTES])
    if stored_crc != calculated_crc:
        raise ValueError(f'SMB1 CRC {stored_crc:04x} != {calculated_crc:04x}')
    if not emg_fs or (imu_count and not imu_fs) or (flex_count and not flex_fs):
        raise ValueError('SMB1 sample rate is zero')
    return {
        'flags': flags,
        'emg_count': emg_count,
        'imu_count': imu_count,
        'flex_count': flex_count,
        'emg_fs': emg_fs,
        'imu_fs': imu_fs,
        'flex_fs': flex_fs,
        'emg_seq': emg_seq,
        'imu_seq': imu_seq,
        'flex_seq': flex_seq,
        't0_us': t0_us,
        'spi_errors': spi_errors,
        'imu_errors': imu_errors,
        'dropped_blocks': dropped_blocks,
        'imu_axes': axes,
    }


p = argparse.ArgumentParser()
p.add_argument('--port', default='/dev/cu.wchusbserial2130')
p.add_argument('--seconds', type=int, default=70)
p.add_argument('--reset', action='store_true', help='Send AT+RST after opening capture to record startup')
a = p.parse_args()
log = pathlib.Path(__file__).parent / ('verify_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '.log')
counts = {
    'boots': 0,
    'blocks': 0,
    'decode_errors': 0,
    'sequence_gaps': 0,
    'stack_overflow': 0,
    'hard_fault': 0,
    'reset_truncated_lines': 0,
    'channel_invalid_blocks': 0,
    'non_nine_axis_blocks': 0,
}
last_seq = None
last_t0_us = None
last_block_host_time = None
last_boot_time = None
pending_decode_error_time = None
max_board_gap_s = 0.0
max_host_gap_s = 0.0
first_diag = {}
last_diag = {}
start = time.monotonic()
serial_class = serial.Serial if serial is not None else SerialPort
with log.open('x') as out, serial_class(a.port, 115200, timeout=0.5) as port:
    print('LOG:', log, flush=True)
    if a.reset:
        writer = os.open(a.port, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            os.write(writer, b'AT+RST\r\n')
        finally:
            os.close(writer)
        out.write('0.000 HOST requested AT+RST (not proof of reset)\n')
    while time.monotonic() - start < a.seconds:
        line = port.readline().decode('utf-8', errors='replace').strip()
        if not line:
            continue
        stamp = time.monotonic() - start
        out.write(f'{stamp:.3f} {line}\n')
        out.flush()
        # A reset can truncate the SMB1 line containing "boot.". The UART
        # init marker is a second, unambiguous boundary for the same boot.
        if 'boot.' in line or 'APP|dbg uart init ok.' in line:
            if last_boot_time is None or stamp - last_boot_time > 5.0:
                counts['boots'] += 1
            last_boot_time = stamp
            if pending_decode_error_time is not None and stamp - pending_decode_error_time <= 2.0:
                counts['decode_errors'] -= 1
                counts['reset_truncated_lines'] += 1
            pending_decode_error_time = None
            # A deliberate reset starts a new sequence and timestamp epoch.
            last_seq = None
            last_t0_us = None
            last_block_host_time = None
            first_diag = {}
        if 'stack overflow' in line.lower():
            counts['stack_overflow'] += 1
        if 'hard fault' in line.lower():
            counts['hard_fault'] += 1
        if line.startswith('SMB1:'):
            try:
                block = decode_smb1(line)
            except (ValueError, struct.error, base64.binascii.Error) as exc:
                counts['decode_errors'] += 1
                pending_decode_error_time = stamp
                print(f'{stamp:.3f} SMB1 decode error: {exc}', flush=True)
                continue
            pending_decode_error_time = None
            counts['blocks'] += 1
            if (block['emg_count'], block['imu_count'], block['flex_count']) != (40, 8, 4) or block['flags'] & 7 != 7:
                counts['channel_invalid_blocks'] += 1
            if not block['flags'] & FLAG_MAG:
                counts['non_nine_axis_blocks'] += 1
            if not first_diag:
                first_diag = block
            if last_seq is not None and block['emg_seq'] != (last_seq + 40) & 0xFFFFFFFF:
                counts['sequence_gaps'] += 1
            if last_t0_us is not None:
                max_board_gap_s = max(max_board_gap_s, (block['t0_us'] - last_t0_us) / 1_000_000)
            if last_block_host_time is not None:
                max_host_gap_s = max(max_host_gap_s, stamp - last_block_host_time)
            last_seq = block['emg_seq']
            last_t0_us = block['t0_us']
            last_block_host_time = stamp
            last_diag = block
        else:
            print(f'{stamp:.3f} {line}', flush=True)
    expected_channels = (last_diag.get('emg_count') == 40 and last_diag.get('imu_count') == 8
                         and last_diag.get('flex_count') == 4)
    clean_diagnostics = (last_diag.get('spi_errors') == 0 and last_diag.get('imu_errors') == 0
                         and last_diag.get('dropped_blocks') == 0)
    elapsed_us = last_diag.get('t0_us', 0) - first_diag.get('t0_us', 0)
    measured_emg_rate = ((last_diag.get('emg_seq', 0) - first_diag.get('emg_seq', 0)) * 1_000_000 / elapsed_us
                         if elapsed_us > 0 else 0.0)
    rate_ok = 475.0 <= measured_emg_rate <= 525.0
    measured_imu_rate = ((last_diag.get('imu_seq', 0) - first_diag.get('imu_seq', 0)) * 1_000_000 / elapsed_us
                         if elapsed_us > 0 and first_diag.get('imu_count') and last_diag.get('imu_count') else 0.0)
    measured_flex_rate = ((last_diag.get('flex_seq', 0) - first_diag.get('flex_seq', 0)) * 1_000_000 / elapsed_us
                          if elapsed_us > 0 and first_diag.get('flex_count') and last_diag.get('flex_count') else 0.0)
    # Also catch a stream that stops before the capture deadline.
    tail_silence_s = time.monotonic() - start - last_block_host_time if last_block_host_time is not None else a.seconds
    passed = (counts['boots'] <= 1 and counts['blocks'] >= 100 and counts['decode_errors'] == 0
              and counts['sequence_gaps'] == 0 and counts['stack_overflow'] == 0
              and counts['hard_fault'] == 0 and expected_channels and clean_diagnostics
              and counts['channel_invalid_blocks'] == 0 and counts['non_nine_axis_blocks'] == 0
              and rate_ok and max_board_gap_s <= 1.0 and max_host_gap_s <= 1.0 and tail_silence_s <= 1.0)
    result = (f'{"PASS" if passed else "FAIL"}: ' +
              ', '.join(f'{key}={value}' for key, value in counts.items()) +
              f', duration={a.seconds}s, measured_emg_rate={measured_emg_rate:.2f}SPS'
              f', measured_imu_rate={measured_imu_rate:.2f}SPS, measured_flex_rate={measured_flex_rate:.2f}SPS'
              f', tail_silence={tail_silence_s:.3f}s'
              f', max_board_gap={max_board_gap_s:.3f}s'
              f', max_host_gap={max_host_gap_s:.3f}s, expected_channels={expected_channels}'
              f', clean_diagnostics={clean_diagnostics}, last_diag={last_diag}')
    out.write(result + '\n')
    print(result, flush=True)
raise SystemExit(0 if passed else 1)
