"""Small 115200 8N1 serial reader with no third-party dependency on macOS."""
import os
import select
import termios
import time


class SerialPort:
    def __init__(self, path, baudrate=115200, timeout=0.5):
        if baudrate != 115200:
            raise ValueError("This fallback currently supports 115200 baud only")
        self.timeout = timeout
        self.buffer = bytearray()
        self.fd = os.open(path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            attrs = termios.tcgetattr(self.fd)
            attrs[0] = 0
            attrs[1] = 0
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[3] = 0
            attrs[4] = termios.B115200
            attrs[5] = termios.B115200
            attrs[6][termios.VMIN] = 0
            attrs[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            termios.tcflush(self.fd, termios.TCIFLUSH)
        except Exception:
            os.close(self.fd)
            raise

    def readline(self):
        newline = self.buffer.find(b"\n")
        if newline >= 0:
            line = bytes(self.buffer[:newline + 1])
            del self.buffer[:newline + 1]
            return line
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return b""
            readable, _, _ = select.select([self.fd], [], [], remaining)
            if not readable:
                return b""
            try:
                chunk = os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            if not chunk:
                return b""
            self.buffer.extend(chunk)
            newline = self.buffer.find(b"\n")
            if newline >= 0:
                line = bytes(self.buffer[:newline + 1])
                del self.buffer[:newline + 1]
                return line

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
