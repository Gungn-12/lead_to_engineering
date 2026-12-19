"""Red/green HITL-free check for the WS63 sleep/wakeup and heartbeat fault."""
import argparse
import datetime
import pathlib
import time
from serial_compat import SerialPort

p = argparse.ArgumentParser()
p.add_argument('--port', default='/dev/cu.wchusbserial2130')
p.add_argument('--seconds', type=int, default=40)
p.add_argument('--heartbeats', type=int, default=5)
a = p.parse_args()
log = pathlib.Path(__file__).parent / ('verify_sleep_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '.log')
start = time.monotonic()
probe_time = None
after_sleep_time = None
heartbeat_count = 0
result = None
with log.open('x') as out, SerialPort(a.port, 115200, timeout=0.5) as port:
    print('LOG:', log, flush=True)
    while time.monotonic() - start < a.seconds:
        line = port.readline().decode('utf-8', errors='replace').strip()
        now = time.monotonic()
        if line:
            stamp = now - start
            out.write(f'{stamp:.3f} {line}\n')
            out.flush()
            print(f'{stamp:.3f} {line}', flush=True)
            if '[DEBUG-tick] 200ms probe' in line and probe_time is None:
                probe_time = now
            if '[DEBUG-startup] after ' in line:
                after_sleep_time = now
            if '[DEBUG-heartbeat]' in line:
                heartbeat_count += 1
        if probe_time is not None and after_sleep_time is None and now - probe_time > 2.0:
            result = 'FAIL: 200ms probe ran, but no after-wait log arrived within 2s'
            break
        if after_sleep_time is not None and heartbeat_count == 0 and now - after_sleep_time > 3.0:
            result = 'FAIL: wait returned, but no heartbeat arrived within 3s'
            break
        if after_sleep_time is not None and heartbeat_count >= a.heartbeats:
            result = f'PASS: after-wait observed and {heartbeat_count} heartbeats arrived'
            break
    if result is None:
        result = (f'FAIL: timeout; probe={probe_time is not None}, '
                  f'after_sleep={after_sleep_time is not None}, heartbeats={heartbeat_count}')
    out.write(result + '\n')
    print(result, flush=True)
raise SystemExit(0 if result.startswith('PASS') else 1)
