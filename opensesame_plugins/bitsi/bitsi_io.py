# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

# The experiment's side of the I/O process (bitsi_child.py): starts and
# stops it, passes on what is written to the box, and keeps the buttons that
# come from it until an item collects them.

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

from libopensesame.exceptions import OSException
from libopensesame.oslogging import oslogger

from . import bitsi_child
from .bitsi_child import NUMBER, pack_frame, read_frame

MS = 10 ** 6

BUTTONS = 'ABCDEFGH'
# What the box sends: presses, releases, sound key and voice key
RESPONSES = BUTTONS + BUTTONS.lower() + 'SV'
# The answer to Analog In
ANALOG_IN = '0123456789\r\n'
# The ID string that a box sends when it starts: 'BITSI ..., Ready!' or
# 'Personal ..., Ready!'. The first characters that no button sends
ID_START = 'BI', 'Pe'
ID_MARK = 'Ready!'

# (s) the I/O process may take to start, to open the port, to answer and to
# end. OpenSesame gives a cleanup 3 s in total
START_TIMEOUT = 20
OPEN_TIMEOUT = 5
ANSWER_TIMEOUT = 3
END_TIMEOUT = 1
# (ms) that the port stays closed to restart the box
RESTART_TIME = 1000
# While the init item starts the box
MAX_RESTARTS = 4
# (ms) for a number after Analog In; firmware without a line end: the number
# is complete when no digit came for this time
ANALOG_IN_TIMEOUT = 200
ANALOG_IN_QUIET = 20
# (ms) extra for a bounce that is still on its way
BOUNCE_MARGIN = 5
# (ms) that a converted time may lie after the present
FUTURE_TOLERANCE = 1


class Collection:
    """The responses that one item collects. times: ms on the clock of the
    experiment. characters: those the item collects. number: how many of
    them, None: all until end (None: no end).
    """

    def __init__(self, characters, onset, timeout, number):
        self.characters = frozenset(characters)
        self.onset = onset
        self.end = None if timeout is None else onset + timeout
        self.number = number
        # (character, time); early: before the onset, since the previous
        # collection ended
        self.responses = []
        self.early = []
        # Of these characters, after the collection ended: early for the next
        # item (character, time, raw time)
        self.late = []
        self._last_raw = None
        # Bounces of these buttons that were dropped
        self.bounces = 0

    @property
    def complete(self):
        return self.number is not None and len(self.responses) >= self.number

    def is_over(self, t, raw):
        """Whether the collection had ended at this time (raw: ns): with its
        last response, or at its end.
        """
        if self.complete:
            return raw > self._last_raw
        return self.end is not None and t >= self.end

    def add(self, character, t, raw):
        if t < self.onset:
            self.early.append((character, t))
        elif self.is_over(t, raw):
            self.late.append((character, t, raw))
        else:
            self.responses.append((character, t))
            self._last_raw = raw


class Debouncer:
    """Drops the bounces of the buttons: a change within `time` (ns) of the
    previous change of that button, together with the change that undoes it
    within that time. A quick change that nothing undoes is a real one: it
    is held until that is certain, and later changes of other buttons wait
    for it, so that they stay in order.
    """

    def __init__(self, time):
        self.time = time
        # Per button: the time of its last change, and a change that is held
        self._last = {}
        self._held = {}
        # Certain changes that wait for a held one from before them
        self._waiting = []

    def add(self, character, t):
        """Returns the changes that are certain now, [(character, time)] in
        the order of their times, and whether a bounce was dropped.
        """
        button = character.upper()
        if not self.time or button not in BUTTONS:
            self._waiting.append((character, t))
            return self._ready(), False
        held = self._held.pop(button, None)
        last = self._last.get(button)
        self._last[button] = t
        if held is not None:
            if held[0] != character and t - held[1] < self.time:
                return self._ready(), True
            self._waiting.append(held)
        if last is not None and t - last < self.time:
            self._held[button] = character, t
        else:
            self._waiting.append((character, t))
        return self._ready(), False

    def release(self, now):
        """Returns the changes that are certain now: also the held ones that
        nothing undid in time.
        """
        for button, held in list(self._held.items()):
            if now - held[1] >= self.time:
                del self._held[button]
                self._waiting.append(held)
        return self._ready()

    def _ready(self):
        self._waiting.sort(key=lambda change: change[1])
        first = min((t for _, t in self._held.values()), default=None)
        ready = [change for change in self._waiting
                 if first is None or change[1] <= first]
        del self._waiting[:len(ready)]
        return ready

    def held(self, characters):
        """The times of the changes that are held, when one of these
        characters is held or waits for them.
        """
        changes = [*self._held.values(), *self._waiting]
        if any(character in characters for character, _ in changes):
            return [t for _, t in self._held.values()]
        return []


class ResponseBuffer:
    """Gives each response of the box to the item that collects it. Not
    thread safe: Bitsi holds its lock.
    """

    def __init__(self, convert, debounce_time):
        self._convert = convert
        self.debouncer = Debouncer(debounce_time * MS)
        self._collections = []
        # Responses that no item collects, since the previous collection
        # ended: early ones for the next item (character, time, raw time)
        self._loose = []
        self._previous = None

    def add(self, character, t):
        certain, bounce = self.debouncer.add(character, t)
        for response in certain:
            self._route(*response)
        if bounce:
            for collection in self._collections:
                if {character.upper(), character.lower()} \
                        & collection.characters:
                    collection.bounces += 1

    def release(self, now):
        for response in self.debouncer.release(now):
            self._route(*response)

    def _route(self, character, raw):
        t = self._convert(raw)
        for collection in self._collections:
            if character in collection.characters:
                collection.add(character, t, raw)
                return
        if self._previous is None or self._previous.is_over(t, raw):
            self._loose.append((character, t, raw))

    def start(self, collection):
        """An item starts to collect."""
        for other in self._collections:
            overlap = other.characters & collection.characters
            if overlap:
                raise OSException(
                    f"Two items collect the same buttons of the BITSI at the "
                    f"same time ({';'.join(sorted(overlap))}): give them "
                    f"different allowed responses, or end the background "
                    f"collection first with a bitsi_collect_buttons_bg_wait "
                    f"or a bitsi_collect_buttons_bg_stop item")
        self._collections.append(collection)
        loose, self._loose = self._loose, []
        for response in loose:
            if response[0] in collection.characters:
                collection.add(*response)
            else:
                self._loose.append(response)

    def end(self, collection):
        """The item is done. What came until the collection ended is not
        early for the next item, what came after it is.
        """
        self._collections.remove(collection)
        self._loose = [response for response in self._loose
                       if collection.is_over(*response[1:])]
        self._loose += collection.late
        self._previous = collection


class Bitsi:
    """A BITSI, opened by the init item: experiment.bitsi.

    clock: a BitsiClock; device: the port; serial_number: of the USB device,
    to find it back when it restarts, or None; id_timeout: how long (s) after
    opening the port the ID string can take; debounce_time: ms, 0: off.
    """

    def __init__(self, clock, device, serial_number=None, id_timeout=5,
                 debounce_time=10):
        self.id_string = None
        self.device = device
        self._clock = clock
        self._id_timeout = id_timeout
        self._buffer = ResponseBuffer(clock.convert, debounce_time)
        # Held for everything below, notified on every message
        self._changed = threading.Condition()
        self._started = False
        self._opened = None
        # Why the box is gone, while it starts
        self._lost = None
        self._text = None
        self._last_character = None
        self._digits = None
        self._answers = {}
        self._number = 0
        self._error = None
        self._warnings = []
        self._closing = False
        self._stderr = tempfile.TemporaryFile()
        self._process = self._start_process({
            'device': device, 'serial_number': serial_number,
            'open_timeout': OPEN_TIMEOUT, 'clock': clock.name,
            'sys_path': [str(path) for path in sys.path]})
        self._reader = threading.Thread(target=self._read_messages,
                                        daemon=True)
        self._reader.start()
        try:
            self._start_box()
        except BaseException:
            self.close()
            raise

    # Starting

    def _start_process(self, settings):
        python = sys.executable
        flags = 0
        if sys.platform == 'win32':
            # OpenSesame runs in pythonw.exe, which has no stdin and stdout
            console = os.path.join(os.path.dirname(python), 'python.exe')
            if os.path.basename(python).lower() == 'pythonw.exe' \
                    and os.path.exists(console):
                python = console
            # Else Windows can let it wait while the experiment is busy, for
            # a clock tick (1 ms) or as long as that lasts
            flags = subprocess.CREATE_NO_WINDOW | \
                subprocess.HIGH_PRIORITY_CLASS
        try:
            return subprocess.Popen(
                [python, os.path.abspath(bitsi_child.__file__),
                 json.dumps(settings)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self._stderr, bufsize=0, creationflags=flags)
        except OSError as e:
            self._stderr.close()
            raise OSException(f'Could not start the I/O process of the '
                              f'BITSI ({python}): {e}') from e

    def _start_box(self):
        # The process starts and opens the port in the meantime
        self._clock.synchronize()
        self._wait_for(lambda: self._opened is not None, START_TIMEOUT)
        self._wait_for_id()
        restarted = False
        for _ in range(MAX_RESTARTS):
            if self._lost is None:
                if self.id_string is not None or restarted:
                    break
                # The box was running already: restart it
                oslogger.debug('BITSI: no ID string, restarting the box')
                restarted = True
            else:
                # A BITSI 2018 restarts 0.6 s after its port was closed: this
                # was just when it was opened
                oslogger.debug(f'BITSI: opening the port again: {self._lost}')
            with self._changed:
                self._opened = self._lost = self.id_string = None
                self._text = ''
            self._send(b'R', NUMBER.pack(RESTART_TIME))
            self._wait_for(lambda: self._opened is not None,
                           RESTART_TIME / 1000 + OPEN_TIMEOUT + ANSWER_TIMEOUT)
            self._wait_for_id()
        with self._changed:
            self._text = None
            self._last_character = None
            self._started = True
            if self._lost is not None:
                self._error = self._lost
        self._check()

    def _wait_for_id(self):
        end = self._opened + self._id_timeout
        with self._changed:
            while self.id_string is None and self._error is None and \
                    self._lost is None:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                self._changed.wait(remaining)
        self._check()

    # Messages from the I/O process, in the reader thread

    def _read_messages(self):
        fd = self._process.stdout.fileno()
        while True:
            try:
                frame = read_frame(fd)
            except OSError:
                frame = None
            with self._changed:
                if frame is None:
                    if self._error is None and not self._closing:
                        self._error = 'its I/O process stopped'
                    self._changed.notify_all()
                    return
                try:
                    self._handle(*frame)
                except Exception as e:
                    # Raised by the item that uses the box next
                    self._error = f'{type(e).__name__}: {e}'
                self._changed.notify_all()

    def _handle(self, kind, t, payload):
        if kind == b'D':
            character = payload.decode('latin-1')
            if self._started:
                self._handle_character(character, t)
            else:
                self._handle_start(character)
        elif kind in b'WP':
            self._answers[NUMBER.unpack(payload)[0]] = t
        elif kind == b'O':
            self.device = payload.decode()
            self._opened = time.monotonic()
            self._text = ''
        elif kind == b'L' and not self._started:
            self._lost = payload.decode()
        elif kind in b'EL':
            self._error = payload.decode()

    def _handle_start(self, character):
        self._text += character
        if character == '\n' and ID_MARK in self._text:
            line = self._text.strip().splitlines()[-1]
            # A button that was pressed before
            match = re.search('(BITSI|Personal).*', line)
            self.id_string = match.group() if match else line

    def _handle_character(self, character, t):
        last, self._last_character = self._last_character, character
        if self._text is not None:
            self._text += character
            if character == '\n':
                self._handle_restart(self._text.strip(), t)
                self._text = None
        elif f'{last}{character}' in ID_START:
            self._text = f'{last}{character}'
        elif character in RESPONSES:
            self._buffer.add(character, t)
        elif character in ANALOG_IN:
            if self._digits is not None:
                self._digits += character
        elif character != 'P':
            self._warnings.append(f'The BITSI sent an unexpected character: '
                                  f'{character!r}')

    def _handle_restart(self, text, t):
        self._warnings.append(
            f'The BITSI restarted during the experiment (at '
            f'{self._clock.convert(t)} ms): buttons and markers around that '
            f'time can be missing, and a response B at that time can be the '
            f'first letter of its ID string ({text})')

    # Used by the items, in the main thread

    def _check(self):
        """Shows the warnings, and raises the error of the I/O process."""
        with self._changed:
            warnings, self._warnings = self._warnings, []
            error = self._error
        for warning in warnings:
            oslogger.warning(warning)
        if error is None:
            return
        try:
            self._process.wait(END_TIMEOUT)
        except subprocess.TimeoutExpired:
            pass
        raise OSException(f'The connection with the BITSI on {self.device} '
                          f'failed: {error}{self._read_stderr()}')

    def _read_stderr(self):
        if self._stderr.closed:
            return ''
        self._stderr.seek(0)
        text = self._stderr.read().decode(errors='replace').strip()
        if text:
            oslogger.error(f'Output of the I/O process of the BITSI: {text}')
            text = f' ({text.splitlines()[-1]})'
        return text

    def _wait_for(self, condition, timeout):
        """Waits for something that the I/O process should do."""
        with self._changed:
            done = self._changed.wait_for(
                lambda: self._error is not None or condition(), timeout)
        self._check()
        if not done:
            raise OSException(f'The I/O process of the BITSI on '
                              f'{self.device} did not answer within '
                              f'{timeout} s{self._read_stderr()}')

    def _send(self, kind, payload):
        if self._closing:
            raise OSException('The BITSI is closed')
        self._check()
        try:
            self._process.stdin.write(pack_frame(kind, 0, payload))
        except OSError:
            # The process ended: its last message says why
            self._wait_for(lambda: False, ANSWER_TIMEOUT)

    def _ask(self, kind, data=b''):
        """Sends a command and returns the time (ns) in its answer."""
        self._number += 1
        number = self._number
        self._send(kind, NUMBER.pack(number) + data)
        self._wait_for(lambda: number in self._answers, ANSWER_TIMEOUT)
        with self._changed:
            return self._answers.pop(number)

    def write(self, data):
        """Writes bytes to the box in one go. Returns when that happened, as
        clock.time().
        """
        return self._clock.convert(self._ask(b'W', data))

    def collect(self, characters, onset, timeout=None, number=1):
        """Starts to collect responses: these characters, from onset
        (clock.time()) until onset + timeout (ms) or until there are
        `number`. End it with finish().
        """
        self.check_clock()
        collection = Collection(characters, onset, timeout, number)
        with self._changed:
            self._buffer.start(collection)
        return collection

    def finish(self, collection, stop=False):
        """Ends a collection: when it is complete or its timeout has passed,
        or with stop now. Returns the time at which it ended: a timeout can
        have passed long before a bg wait item runs.
        """
        try:
            if stop:
                now = self._clock.convert(self._clock.now())
                if collection.end is None or now < collection.end:
                    collection.end = now
            self._wait_until_done(collection)
            t = self._clock.convert(self._clock.now())
            # A change that was held comes after a later one of another button
            for responses in collection.responses, collection.early:
                responses.sort(key=lambda response: response[1])
            for character, t_response in collection.responses:
                if t_response > t + FUTURE_TOLERANCE:
                    raise OSException(
                        f"The time of response '{character}' of the BITSI, "
                        f"{t_response} ms, is later than now, {t} ms: the "
                        f"clocks are not synchronized")
        finally:
            with self._changed:
                self._buffer.end(collection)
        if collection.complete or collection.end is None:
            return t
        return min(t, collection.end)

    def _wait_until_done(self, collection):
        self._check()
        with self._changed:
            while not collection.complete and self._error is None:
                now = self._clock.now()
                remaining = None
                if collection.end is not None:
                    remaining = collection.end - self._clock.convert(now)
                    if remaining <= 0:
                        break
                self._wait_changed(collection, now, remaining)
        self._check()
        if collection.complete:
            return
        # Everything from before the end is here once this is answered,
        # except a change that can still be a bounce
        self._ask(b'P')
        with self._changed:
            while not collection.complete and self._error is None and \
                    self._buffer.debouncer.held(collection.characters):
                self._wait_changed(collection, self._clock.now(), None)
        self._check()

    def _wait_changed(self, collection, now, remaining):
        """Waits (ms, None: no limit) for a message, or until a change that
        is held is certain.
        """
        debouncer = self._buffer.debouncer
        # Messages that are on their way get some time to arrive
        self._buffer.release(now - BOUNCE_MARGIN * MS)
        held = debouncer.held(collection.characters)
        if collection.complete:
            return
        if held:
            certain = (min(held) + debouncer.time - now) / MS + BOUNCE_MARGIN
            remaining = certain if remaining is None \
                else min(remaining, certain)
        self._changed.wait(None if remaining is None
                           else max(remaining, 0) / 1000)

    def analog_in(self, channel):
        """Returns the value (int) of analog input 1-4, or None when the box
        did not answer.
        """
        with self._changed:
            self._digits = ''
        self.write(f'A{channel}'.encode())
        end = time.monotonic() + ANALOG_IN_TIMEOUT / 1000
        with self._changed:
            while self._error is None and not self._digits.endswith('\n'):
                digits = self._digits
                wait = end - time.monotonic()
                if digits:
                    wait = ANALOG_IN_QUIET / 1000
                if wait <= 0:
                    break
                self._changed.wait(wait)
                if digits and self._digits == digits:
                    break
            digits, self._digits = self._digits.strip(), None
        self._check()
        return int(digits) if digits else None

    def check_clock(self):
        """Raises an error when the clocks don't agree anymore."""
        deviation = self._clock.check()
        if deviation > FUTURE_TOLERANCE:
            raise OSException(f'The clock of the BITSI and the clock of the '
                              f'experiment differ by {deviation} ms')

    def close(self):
        """Ends the I/O process, which closes the port. Doesn't raise."""
        if self._closing:
            return
        self._closing = True
        for close in (self._process.stdin.close, self._wait_for_end,
                      self._stderr.close):
            try:
                close()
            except Exception as e:
                oslogger.warning(f'Closing the BITSI: {e}')
        for warning in self._warnings:
            oslogger.warning(warning)

    def _wait_for_end(self):
        try:
            code = self._process.wait(END_TIMEOUT)
        except subprocess.TimeoutExpired:
            self._process.kill()
            code = self._process.wait(END_TIMEOUT)
            oslogger.warning('The I/O process of the BITSI did not end by '
                             'itself and was killed')
        self._reader.join(END_TIMEOUT)
        self._process.stdout.close()
        if code and self._error is None:
            oslogger.warning(f'The I/O process of the BITSI ended with exit '
                             f'code {code}{self._read_stderr()}')
