# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

# Converts the time stamps of the I/O process to the time of the experiment
# (clock.time() of the backend). Both processes read the same clock of the
# computer, the one that the backend's clock is based on, so there is one
# constant offset between them: nothing drifts.

import sys
import time

from libopensesame.exceptions import OSException
from libopensesame.oslogging import oslogger
from openexp.backend import backend_guess

from .bitsi_child import CLOCKS

SECOND = 10 ** 9
MS = 10 ** 6
# (ms) that a converted time may differ from clock.time()
TOLERANCE = 1
CHECK_READS = 5
# (ns) that a reading may lie outside its bounds: rounding of the start
SLACK = 2000


def make_clock(experiment):
    """Returns the BitsiClock for the clock backend of the experiment."""
    backend = backend_guess(experiment, 'clock')
    if backend == 'legacy':
        return LegacyClock(experiment.clock)
    if backend == 'psycho':
        return PsychoClock(experiment.clock)
    raise OSException(f"The BITSI plugin supports the clocks 'legacy' and "
                      f"'psycho', not '{backend}'")


class BitsiClock:
    """Base class. name: the clock (in CLOCKS) that both processes read."""

    name = 'perf_counter'

    def __init__(self, clock):
        self._time = clock.time
        self.now = CLOCKS[self.name]

    def synchronize(self):
        """Measures the offset between the two clocks."""
        raise NotImplementedError()

    def convert(self, t):
        """Returns a time of the I/O process (ns) as clock.time() (ms) would
        have read it at that moment.
        """
        raise NotImplementedError()

    def check(self):
        """Returns how far (ms) clock.time() is now from the converted time:
        0 when it lies between the readings just before and after it.
        """
        return min(self._deviation(*self._read()) for _ in range(CHECK_READS))

    def _read(self):
        """Reads the experiment's clock between two readings of the other."""
        before = self.now()
        t = self._time()
        return before, t, self.now()

    def _deviation(self, before, t, after):
        return max(self.convert(before - SLACK) - t,
                   t - self.convert(after + SLACK), 0)


class LegacyClock(BitsiClock):
    """pygame.time.get_ticks(): whole ms since SDL started. SDL 2 on Linux
    computes them from the seconds and the nanoseconds separately, and C
    rounds the nanoseconds towards zero (src/timer/unix/SDL_systimer.c):

        (sec - start_sec) * 1000 + (nsec - start_nsec) / 1000000

    So it rounds down, but up while nsec < start_nsec. SDL on Windows
    rounds down (src/timer/windows/SDL_systimer.c). start is found from the
    ticks themselves.
    """

    if sys.platform.startswith('linux'):
        name = 'monotonic_raw'

    # (ns) of reading the ticks, and from where in the second (Linux)
    READ_TIME = 5 * MS
    READ_FROM = SECOND - 10 * MS

    def __init__(self, clock):
        super().__init__(clock)
        self._start = None
        self._split_seconds = False

    def synchronize(self):
        if self.name != 'monotonic_raw':
            reads = self._read_ticks()
            self._start = self._find_start(reads)
            self._check_model(reads)
            return
        # The ticks just before and just after a new second show whether SDL
        # rounds up in a part of each second
        time.sleep((self.READ_FROM - self.now() % SECOND) % SECOND / SECOND)
        before = self._read_ticks()
        time.sleep((SECOND - self.now() % SECOND) / SECOND)
        after = self._read_ticks()
        starts = [self._find_start(before), self._find_start(after)]
        for split_seconds in True, False:
            for start in starts + [start + MS for start in starts]:
                self._split_seconds = split_seconds
                self._start = start
                if self._deviates(before + after) == 0:
                    self._check_model(before + after)
                    return
        self._check_model(before + after)

    def _read_ticks(self):
        end = self.now() + self.READ_TIME
        reads = [self._read()]
        while reads[-1][0] < end:
            reads.append(self._read())
        return reads

    def _find_start(self, reads):
        """Returns when the ticks started, if they are rounded down: each
        read gives bounds, also when the process was interrupted during it.
        """
        low = max(before - (t + 1) * MS for before, t, _ in reads)
        high = min(after - t * MS for _, t, after in reads)
        self.spread = (high - low) / MS
        return round((low + high) / 2)

    def _deviates(self, reads):
        return max(self._deviation(*read) for read in reads)

    def _check_model(self, reads):
        deviation = self._deviates(reads)
        oslogger.debug(f'BITSI: clock {self.name}, start {self._start} ns, '
                       f'split seconds {self._split_seconds}, deviation '
                       f'{deviation} ms, spread {self.spread:.4f} ms')
        if deviation > TOLERANCE:
            raise OSException(f'The clock of the BITSI and the clock of the '
                              f'experiment could not be synchronized: they '
                              f'differ by {deviation} ms')

    def convert(self, t):
        if not self._split_seconds:
            return float((t - self._start) // MS)
        seconds = t // SECOND - self._start // SECOND
        ns = t % SECOND - self._start % SECOND
        ms = ns // MS if ns >= 0 else -(-ns // MS)
        return float(seconds * 1000 + ms)


class PsychoClock(BitsiClock):
    """psychopy.core.getTime(): the seconds since PsychoPy was imported, on
    the clock that psychopy.clock.getTime() reads. That is psychtoolbox's
    GetSecs when it is installed (Linux: the time of day; Windows: the
    performance counter), otherwise the performance counter.
    """

    READS = 200

    def __init__(self, clock):
        from psychopy import clock as psychopy_clock
        # The smallest of some reads: the process can be interrupted between
        # the two clocks
        differences = {
            name: min(abs(psychopy_clock.getTime() - now() / SECOND)
                      for _ in range(CHECK_READS))
            for name, now in CLOCKS.items()}
        name = min(differences, key=differences.get)
        # Otherwise a clock with another zero: check() shows whether it runs
        # like the performance counter
        if differences[name] * 1000 < TOLERANCE:
            self.name = name
        super().__init__(clock)
        self._offset = None
        oslogger.debug(f'BITSI: clock {self.name}, psychtoolbox '
                       f'{psychopy_clock.havePTB}')

    def synchronize(self):
        # The read that took the shortest is the most precise
        before, t, after = min((self._read() for _ in range(self.READS)),
                               key=lambda read: read[2] - read[0])
        self._offset = t * MS - (before + after) / 2
        self.spread = (after - before) / MS
        oslogger.debug(f'BITSI: spread {self.spread:.4f} ms')

    def convert(self, t):
        return (t + self._offset) / MS
