"""Observe independent WS63 sleepers and the app task without early exit.

Idle probe messages are optional: the fixed firmware deliberately removes them
because printing inside the 1 KiB idle task caused a stack overflow.
"""
import argparse
import datetime
import pathlib
import time
from serial_compat import SerialPort

p = argparse.ArgumentParser()
p.add_argument('--port', default='/dev/cu.wchusbserial2130')
p.add_argument('--seconds', type=int, default=40)
a = p.parse_args()
log = pathlib.Path(__file__).parent / ('verify_dual_sleep_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '.log')
start = time.monotonic()
counts = {
    'boots': 0,
    'collector_after': 0,
    'collector_heartbeat': 0,
    'monitor_before': 0,
    'monitor_after': 0,
    'idle_entered': 0,
    'idle_before_kick': 0,
    'idle_after_kick': 0,
    'sys_info': 0,
    'stack_overflow': 0,
    'hard_fault': 0,
}
with log.open('x') as out, SerialPort(a.port, 115200, timeout=0.5) as port:
    print('LOG:', log, flush=True)
    while time.monotonic() - start < a.seconds:
        line = port.readline().decode('utf-8', errors='replace').strip()
        if not line:
            continue
        stamp = time.monotonic() - start
        out.write(f'{stamp:.3f} {line}\n')
        out.flush()
        print(f'{stamp:.3f} {line}', flush=True)
        if 'romboot' in line.lower() or '[DEBUG-tick] clock start' in line:
            counts['boots'] += 1
        if '[DEBUG-startup] after sleep' in line:
            counts['collector_after'] += 1
        if '[DEBUG-heartbeat]' in line:
            counts['collector_heartbeat'] += 1
        if '[DEBUG-monitor] before ' in line:
            counts['monitor_before'] += 1
        if '[DEBUG-monitor] after ' in line:
            counts['monitor_after'] += 1
        if '[DEBUG-idle] entered ' in line:
            counts['idle_entered'] += 1
        if '[DEBUG-idle] before watchdog kick' in line:
            counts['idle_before_kick'] += 1
        if '[DEBUG-idle] after watchdog kick' in line:
            counts['idle_after_kick'] += 1
        if '[SYS INFO]' in line:
            counts['sys_info'] += 1
        if 'stack overflow' in line.lower():
            counts['stack_overflow'] += 1
        if 'hard fault' in line.lower():
            counts['hard_fault'] += 1
    passed = (counts['collector_after'] >= 1 and counts['collector_heartbeat'] >= 3
              and counts['monitor_after'] >= 3 and counts['sys_info'] >= 1
              and counts['boots'] <= 1 and counts['stack_overflow'] == 0
              and counts['hard_fault'] == 0)
    result = ('PASS' if passed else 'FAIL') + ': ' + ', '.join(f'{key}={value}' for key, value in counts.items())
    out.write(result + '\n')
    print(result, flush=True)
raise SystemExit(0 if passed else 1)
