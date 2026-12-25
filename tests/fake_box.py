# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""A BITSI on a pseudo terminal (Linux), for the tests and to try the plugin
without a box. It follows the firmware sources:

- 2018: Teensy. Closed for more than 0.6 s it restarts; its port (here a
  symbolic link) is then gone for a moment, and it sends its ID string after
  its port is opened. Answers Analog In with a line end.
- 2014: Duemilanove. Restarts each time its port is opened (DTR). No Pulse
  Out and Pulse Time, no line end after Analog In.

A pseudo terminal has no USB, no latency timer and no DTR: this tests what
the plugin does, not how precise a real box is.

    python tests/fake_box.py [--firmware 2014] [--mode simple] [--press 500]
"""

import argparse
import fcntl
import glob
import os
import pty
import select
import struct
import tempfile
import threading
import time
import tty

VALUE_COMMANDS = {2018: b'MYZPXCDAL', 2014: b'MYZCDAL'}
ID_STRINGS = {('extended', 2018): b'BITSI_extend mode, Ready! w:2018\r\n',
              ('simple', 2018): b'BITSI mode, Ready! w:2018\r\n',
              ('extended', 2014): b'BITSI_extend mode, Ready!\r\n',
              ('simple', 2014): b'BITSI mode, Ready!\r\n'}
# (s) the ID string comes after the port was opened, and a port that is
# closed restarts the box after
ID_DELAY = {2018: 0.45, 2014: 1.2}
RESTART_DELAY = 0.6
GONE_TIME = 0.37
# The number of a pty (linux/tty.h; only in termios since Python 3.14)
TIOCGPTN = 0x80045430


class FakeBox:

    def __init__(self, firmware=2018, mode='extended', running=False,
                 id_string=None, analog=None, drops=()):
        """running: the box was started before and sends no ID string until
        it is restarted. drops: how long (s) after each of the first times
        that its port is opened a 2018 box restarts: it was opened 0.6 s
        after the port was closed.
        """
        self.firmware = firmware
        self.mode = mode
        self.id_string = ID_STRINGS[mode, firmware] if id_string is None \
            else id_string
        self.analog = {1: 0, 2: 1023, 3: 5, 4: 77} if analog is None \
            else analog
        self._drops = list(drops)
        self._drop_at = None
        # Per restart: whether a process still had the old port open when the
        # box came back. Linux then gives the box another name (ttyACM1)
        self.held = []
        self.folder = tempfile.mkdtemp(prefix='fake_box_')
        self.port = os.path.join(self.folder, 'ttyACM0')
        # What the outputs of the box did: (time, value)
        self.markers = []
        self.commands = []
        # Bytes that the box ignored
        self.ignored = b''
        # When what was sent: (time.perf_counter_ns(), bytes)
        self.sent = []
        self.starts = 0
        self.opened = False
        self._command = None
        self._booted = running
        self._closed_at = None
        self._id_at = None
        self._pulse_time = 0.1
        self._pulse_end = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._create()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _create(self):
        self._master, slave = pty.openpty()
        tty.setraw(slave)
        name = os.ttyname(slave)
        os.close(slave)
        os.symlink(name, self.port)

    def _remove(self):
        if os.path.islink(self.port):
            os.unlink(self.port)

    def _is_open(self):
        """Hangup on the master: no process has the port open."""
        poll = select.poll()
        poll.register(self._master, select.POLLIN)
        events = poll.poll(0)
        return not (events and events[0][1] & select.POLLHUP)

    def send(self, data):
        with self._lock:
            self.sent.append((time.perf_counter_ns(), data))
            os.write(self._master, data)

    def press(self, button, duration=0.08):
        self.send(button.upper().encode())
        time.sleep(duration)
        self.send(button.lower().encode())

    def unplug(self):
        self._stop.set()
        self._thread.join()
        self._remove()
        os.close(self._master)

    def restart(self):
        """A box whose USB chip stays connected (2014) starts again."""
        self.starts += 1
        self.send(self.id_string)

    def close(self):
        if not self._stop.is_set():
            self.unplug()
        os.rmdir(self.folder)

    def _run(self):
        while not self._stop.is_set():
            now = time.monotonic()
            is_open = self._is_open()
            if is_open and not self.opened:
                if self.firmware == 2014:
                    self._booted = False
                if self._drops:
                    self._drop_at = now + self._drops.pop(0)
                if not self._booted:
                    self._id_at = now + ID_DELAY[self.firmware]
            if not is_open and self.opened:
                self._closed_at = now
            self.opened = is_open
            if self._drop_at is not None and now >= self._drop_at:
                # USB goes away under the open port
                self._drop_at = self._id_at = self._closed_at = None
                self._remove()
                with self._lock:
                    name = self._name()
                    os.close(self._master)
                    time.sleep(GONE_TIME)
                    self.held.append(self._is_held(name))
                    self._create()
                self._booted = self.opened = False
                self._command = None
                continue
            if self.firmware == 2018 and not is_open and \
                    self._closed_at is not None and \
                    now - self._closed_at > RESTART_DELAY:
                self._remove()
                time.sleep(GONE_TIME)
                self._closed_at = None
                self._booted = False
                self._command = None
                os.symlink(self._name(), self.port)
            if is_open and self._id_at is not None and now >= self._id_at:
                self._id_at = None
                self._booted = True
                self.starts += 1
                self.send(self.id_string)
            if self._pulse_end is not None and now >= self._pulse_end:
                self._pulse_end = None
                self._output(0)
            if not is_open:
                time.sleep(0.002)
                continue
            if select.select([self._master], [], [], 0.001)[0]:
                try:
                    data = os.read(self._master, 64)
                except OSError:
                    continue  # Just closed
                # The 2014 firmware is deaf until it has started
                if self._booted:
                    for value in data:
                        self._receive(value)
                else:
                    self.ignored += data

    @staticmethod
    def _is_held(name):
        # Not a new pty with the same number, of another test
        for link in glob.glob('/proc/[0-9]*/fd/*'):
            try:
                if os.readlink(link) == f'{name} (deleted)':
                    return True
            except OSError:
                pass  # Closed meanwhile
        return False

    def _name(self):
        """The name of the pty that belongs to the master."""
        number = fcntl.ioctl(self._master, TIOCGPTN, b'\0' * 4)
        return f'/dev/pts/{struct.unpack("I", number)[0]}'

    def _output(self, value):
        self.markers.append((time.perf_counter_ns(), value))

    def _receive(self, value):
        if self.mode == 'simple':
            self._output(value)
            return
        if self._command is None:
            if value in VALUE_COMMANDS[self.firmware]:
                self._command = chr(value)
            elif value == ord('T'):
                self.commands.append('T')
            else:
                self.ignored += bytes([value])
            return
        command, self._command = self._command, None
        if command == 'M':
            self._output(value)
        elif command == 'P':
            self._output(value)
            self._pulse_end = time.monotonic() + self._pulse_time
        elif command == 'X':
            self._pulse_time = value / 1000
            self.commands.append(f'X{value}')
        elif command == 'A':
            answer = str(self.analog[value - ord('0')]).encode()
            self.commands.append(f'A{chr(value)}')
            if self.firmware == 2018:
                answer += b'\r\n'
            self.send(answer)
        elif command in 'YZ':
            self.commands.append(f'{command}{value}')
        else:
            self.commands.append(f'{command}{chr(value)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--firmware', type=int, choices=(2018, 2014),
                        default=2018)
    parser.add_argument('--mode', choices=('extended', 'simple'),
                        default='extended')
    parser.add_argument('--press', type=int, default=0,
                        help='press A every this many ms')
    args = parser.parse_args()
    box = FakeBox(args.firmware, args.mode)
    print(box.port, flush=True)
    shown = 0
    try:
        while True:
            time.sleep(args.press / 1000 or 0.1)
            if args.press and box.opened:
                box.press('A', 0.05)
            for _, value in box.markers[shown:]:
                print(f'Marker {value}', flush=True)
            shown = len(box.markers)
    except KeyboardInterrupt:
        pass
    finally:
        box.close()


if __name__ == '__main__':
    main()
