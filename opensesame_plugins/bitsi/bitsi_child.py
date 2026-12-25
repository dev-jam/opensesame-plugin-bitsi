# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

# The I/O process of the plugin: the only process that opens the port of
# the buttonbox. bitsi_io.py starts it as a separate Python process, so
# that nothing the experiment does can delay the timestamps. It is run as a
# script, not imported from the package: it needs only the standard library
# and pyserial.
#
#     python bitsi_child.py '<settings as JSON>'
#
# It reads commands from stdin and writes messages to stdout, both as
# binary frames: kind (one character), payload length, time (ns of the clock
# in the settings; 0 in commands), payload.
#
# Commands:
#     W  write to the box (payload: 4 bytes id, then the data)
#     P  answer with P (payload: 4 bytes id): everything that was read
#        before is then with the experiment
#     R  close the port, wait (payload: 4 bytes, ms) and open it again
#
# Messages:
#     H  the process runs, the port is not open yet
#     O  the port is open (payload: its name)
#     D  one byte from the box, with the time at which it was read
#     W  written (payload: id), with the time just before the write
#     P  the answer to P (payload: id)
#     L  the box is gone (payload: text), before the first W or P: R opens it
#        again
#     E  an error (payload: text); the process ends
#
# The process ends when stdin closes, which also happens when the
# experiment process is killed: the port is then always free again.

import json
import os
import signal
import struct
import sys
import threading
import time

HEADER = struct.Struct('<cHq')
NUMBER = struct.Struct('<I')

BAUDRATE = 115200
# (s) between two attempts to open the port, and to interrupt a read
OPEN_INTERVAL = 0.02
CANCEL_INTERVAL = 0.05
# (s) a write to the box may take
WRITE_TIMEOUT = 1

# The clocks that the experiment's clock can be based on (bitsi_clock.py).
# All processes of the computer see the same time on each of them
CLOCKS = {'perf_counter': time.perf_counter_ns,
          'realtime': time.time_ns}
if hasattr(time, 'CLOCK_MONOTONIC_RAW'):
    CLOCKS['monotonic_raw'] = \
        lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def read_exactly(fd, size):
    """Reads size bytes, or returns None when the pipe was closed."""
    data = b''
    while len(data) < size:
        part = os.read(fd, size - len(data))
        if not part:
            return None
        data += part
    return data


def read_frame(fd):
    """Returns (kind, time, payload), or None when the pipe was closed."""
    header = read_exactly(fd, HEADER.size)
    if header is None:
        return None
    kind, size, t = HEADER.unpack(header)
    payload = read_exactly(fd, size) if size else b''
    if payload is None:
        return None
    return kind, t, payload


def pack_frame(kind, t=0, payload=b''):
    return HEADER.pack(kind, len(payload), t) + payload


class IOProcess:

    def __init__(self, settings, fd_in, fd_out):
        self._device = settings['device']
        self._serial_number = settings['serial_number']
        self._open_timeout = settings['open_timeout']
        self._now = CLOCKS[settings['clock']]
        self._fd_in = fd_in
        self._fd_out = fd_out
        self._send_lock = threading.Lock()
        self._port = None
        self._reader = None
        self._opener = None
        self._closing = False
        # Until the first write or ping
        self._starting = True

    def send(self, kind, t, payload=b''):
        data = pack_frame(kind, t, payload)
        with self._send_lock:
            while data:
                data = data[os.write(self._fd_out, data):]

    def fail(self, message):
        """Reports an error and ends the process, from any thread."""
        try:
            self.send(b'E', self._now(), message.encode()[:60000])
        except OSError:
            pass  # The experiment process is gone
        os._exit(1)

    def run(self):
        self.send(b'H', self._now())
        self._start_opening()
        while True:
            frame = read_frame(self._fd_in)
            if frame is None:
                break
            kind, _, payload = frame
            if kind in (b'W', b'P'):
                self._starting = False
            if kind == b'W':
                self._write(payload[:NUMBER.size], payload[NUMBER.size:])
            elif kind == b'P':
                self.send(b'P', self._now(), payload)
            elif kind == b'R':
                self._close()
                self._start_opening(NUMBER.unpack(payload)[0] / 1000)
            else:
                self.fail(f'Unknown command {kind!r}')
        if self._opener.is_alive():
            os._exit(0)
        self._close()

    def _start_opening(self, delay=0):
        """Opens the port in a thread: the main thread keeps reading, so that
        the process also ends at once when the experiment process is killed
        while the box is gone.
        """
        self._opener = threading.Thread(target=self._try_open, args=(delay,),
                                        daemon=True)
        self._opener.start()

    def _try_open(self, delay):
        time.sleep(delay)
        try:
            self._open()
        except ImportError as e:
            self.fail(f'The pyserial package could not be imported ({e})')
        except OSError:
            pass  # The experiment process is gone: the main thread ends
        except Exception as e:
            self.fail(f'Could not open the port: {e}')

    def _write(self, number, data):
        t = self._now()
        try:
            self._port.write(data)
        except Exception as e:
            self.fail(f'Could not write to the port: {e}')
        self.send(b'W', t, number)

    @staticmethod
    def _ports():
        from serial.tools import list_ports
        return ', '.join(sorted(info.device for info in
                                list_ports.comports())) or 'none'

    def _find_device(self):
        """The port name of the box now, or None while it is gone. After a
        restart the box can come back under another name.
        """
        from serial.tools import list_ports
        if self._serial_number is None:
            return self._device
        devices = [info.device for info in list_ports.comports()
                   if info.serial_number == self._serial_number]
        if self._device in devices or not devices:
            return self._device if devices else None
        return devices[0]

    def _open(self):
        """Opens the port. A BITSI 2018 restarts when its port is closed,
        and its port is then gone for a moment: retry until the timeout.
        """
        import serial
        t_end = time.monotonic() + self._open_timeout
        error = 'the box is not connected'
        while True:
            device = self._find_device()
            if device is not None:
                try:
                    # exclusive: on Linux two processes could otherwise
                    # open the port, and each would get a part of the bytes
                    # (Windows never allows that)
                    self._port = serial.Serial(
                        device, BAUDRATE, exclusive=True,
                        write_timeout=WRITE_TIMEOUT)
                    break
                except ImportError:
                    raise
                except Exception as e:
                    # Also termios.error, when the box goes away meanwhile
                    error = str(e)
            if time.monotonic() > t_end:
                self.fail(f'Could not open the port: {error}. Serial ports of '
                          f'this computer: {self._ports()}')
            time.sleep(OPEN_INTERVAL)
        self._closing = False
        # Before the reader starts: no byte comes before this message
        self.send(b'O', self._now(), device.encode())
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        """The reader thread: waits for a byte, stamps it, passes it on."""
        port = self._port
        try:
            while not self._closing:
                data = port.read(1)
                if data:
                    self.send(b'D', self._now(), data)
        except Exception as e:
            if self._closing:
                return
            error = f'The connection was lost: {e}'
            if self._starting:
                # At once: when the port is still open when the box comes
                # back, Linux gives the box another name
                self._close_port(port)
                # The box can be restarting: the experiment process decides
                self.send(b'L', self._now(), error.encode())
            else:
                self.fail(error)

    @staticmethod
    def _close_port(port):
        try:
            port.close()
        except Exception:
            pass  # The box is gone

    def _close(self):
        self._opener.join()
        self._closing = True
        while self._reader.is_alive():
            # Again when the reader was just between two reads
            try:
                self._port.cancel_read()
            except Exception:
                pass  # The reader just closed the port
            self._reader.join(CANCEL_INTERVAL)
        self._close_port(self._port)
        self._port = None


def main():
    # Ctrl+C in a terminal goes to all its processes: the experiment decides
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # The frames have the real stdout for themselves: anything that a library
    # prints goes to stderr
    fd_in = 0
    fd_out = os.dup(1)
    os.dup2(2, 1)
    if sys.platform == 'win32':
        import msvcrt
        msvcrt.setmode(fd_in, os.O_BINARY)
        msvcrt.setmode(fd_out, os.O_BINARY)
    settings = json.loads(sys.argv[1])
    # Find pyserial where the experiment process finds it
    sys.path[:] = settings['sys_path']
    process = IOProcess(settings, fd_in, fd_out)
    try:
        process.run()
    except OSError:
        # The experiment process is gone: the port closes with this process
        pass


if __name__ == '__main__':
    main()
