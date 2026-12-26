# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""The parts without a process: debouncer, response buffer and clocks."""

import random
import sys
import time
import types

import pytest
from libopensesame.exceptions import OSException
from opensesame_plugins.bitsi import bitsi_clock
from opensesame_plugins.bitsi.bitsi_io import (Collection, Debouncer,
                                               ResponseBuffer)

MS = 10 ** 6


def debounce(changes, time=10, end=1000):
    """changes and result: [(character, ms)]"""
    debouncer = Debouncer(time * MS)
    result = []
    bounces = 0
    for character, t in changes:
        result += debouncer.release(t * MS)
        certain, bounce = debouncer.add(character, t * MS)
        result += certain
        bounces += bounce
    result += debouncer.release(end * MS)
    return [(character, t // MS) for character, t in result], bounces


@pytest.mark.parametrize('changes, expected, bounces', [
    # A normal press and release
    ([('A', 0), ('a', 80)], [('A', 0), ('a', 80)], 0),
    # Bounces at the press and at the release: the first edge counts
    ([('A', 0), ('a', 3), ('A', 4), ('a', 80), ('A', 83), ('a', 85)],
     [('A', 0), ('a', 80)], 2),
    # Bounces one after the other
    ([('A', 0), ('a', 6), ('A', 8), ('a', 14), ('A', 16), ('a', 90)],
     [('A', 0), ('a', 90)], 2),
    # A press shorter than the time is a real one
    ([('A', 0), ('a', 8)], [('A', 0), ('a', 8)], 0),
    ([('A', 0), ('a', 8), ('A', 30)], [('A', 0), ('a', 8), ('A', 30)], 0),
    # Other buttons wait for it, and stay in order
    ([('A', 0), ('a', 4), ('B', 6)], [('A', 0), ('a', 4), ('B', 6)], 0),
    ([('A', 0), ('a', 4), ('B', 6), ('A', 7)], [('A', 0), ('B', 6)], 1),
    ([('A', 0), ('a', 4), ('S', 6)], [('A', 0), ('a', 4), ('S', 6)], 0),
    # At the limit it is not a bounce
    ([('A', 0), ('a', 10), ('A', 20)], [('A', 0), ('a', 10), ('A', 20)], 0),
    # Buttons don't affect each other, nor the sound and voice key
    ([('A', 0), ('B', 1), ('a', 50), ('b', 51)],
     [('A', 0), ('B', 1), ('a', 50), ('b', 51)], 0),
    ([('S', 0), ('S', 1), ('V', 2)], [('S', 0), ('S', 1), ('V', 2)], 0),
])
def test_debouncer(changes, expected, bounces):
    assert debounce(changes) == (expected, bounces)


def test_debouncer_off():
    changes = [('A', 0), ('a', 1), ('A', 2)]
    assert debounce(changes, time=0) == (changes, 0)


def test_debouncer_random_bounces():
    """Any bounces shorter than the time leave exactly the real changes."""
    generator = random.Random(1)
    for _ in range(300):
        real, changes = [], []
        t = 0
        for i in range(10):
            t += generator.randint(100, 200)
            down, up = ('A', 'a') if i % 2 == 0 else ('a', 'A')
            real.append((down, t))
            changes.append((down, t))
            for _ in range(generator.randint(0, 4)):
                t += generator.randint(1, 9)
                changes.append((up, t))
                t += generator.randint(1, 9)
                changes.append((down, t))
        assert debounce(changes, end=t + 100)[0] == real


def make_buffer(time=0):
    return ResponseBuffer(lambda t: t / MS, time)


def feed(buffer, *responses):
    for character, t in responses:
        buffer.add(character, t * MS)


def test_early_and_responses():
    buffer = make_buffer()
    feed(buffer, ('A', 10), ('a', 90), ('B', 95))
    first = Collection('AB', 100, 1000, 1)
    buffer.start(first)
    # Still on its way at the onset
    feed(buffer, ('A', 99), ('A', 100), ('B', 120))
    assert first.early == [('A', 10), ('B', 95), ('A', 99)]
    assert first.responses == [('A', 100)] and first.complete
    # What came after the last response is early for the next item, also
    # what the item saw itself (A)
    feed(buffer, ('A', 145))
    buffer.end(first)
    feed(buffer, ('b', 99.9), ('b', 149), ('a', 170))
    second = Collection('Aab', 200, None, None)
    buffer.start(second)
    assert sorted(second.early, key=lambda response: response[1]) == \
        [('A', 145), ('b', 149), ('a', 170)]
    feed(buffer, ('A', 5000))
    assert second.responses == [('A', 5000)] and not second.complete


def test_timeout_is_exact():
    buffer = make_buffer()
    collection = Collection('A', 100, 50, None)
    buffer.start(collection)
    feed(buffer, ('A', 100), ('A', 149), ('A', 150))
    assert collection.responses == [('A', 100), ('A', 149)]


def test_every_response_goes_somewhere():
    """One item after the other, on a clock with whole ms: each response is
    a response or an early response of one of them, also when it comes while
    an item ends.
    """
    generator = random.Random(3)
    for _ in range(300):
        buffer = ResponseBuffer(lambda t: float(t // MS), 0)
        got, sent = [], []
        raw = 0
        collection = None
        for i in range(40):
            onset = raw + generator.randrange(MS)
            for _ in range(generator.randrange(3)):
                raw += generator.randrange(1, MS)
                sent.append(raw // MS)
                buffer.add('A', raw)
            onset = max(onset, raw)
            raw = onset
            collection = Collection('A', float(onset // MS),
                                    generator.choice([None, 1, 2, 5]),
                                    generator.choice([None, 1, 2]))
            buffer.start(collection)
            for _ in range(generator.randrange(5)):
                raw += generator.randrange(1, 3 * MS)
                sent.append(raw // MS)
                buffer.add('A', raw)
            if not collection.complete:
                # The timeout has passed, or a stop
                now = float(raw // MS)
                collection.end = min(collection.end or now, now)
            buffer.end(collection)
            got += collection.early + collection.responses
        last = Collection('A', 1e9, None, None)
        buffer.start(last)
        got += last.early
        assert sorted(t for _, t in got) == sorted(sent)


def test_two_items_at_the_same_time():
    buffer = make_buffer()
    background = Collection('AE', 0, None, None)
    foreground = Collection('S', 10, None, 1)
    buffer.start(background)
    buffer.start(foreground)
    feed(buffer, ('A', 20), ('S', 21), ('E', 22), ('B', 23))
    assert foreground.responses == [('S', 21)]
    buffer.end(foreground)
    feed(buffer, ('A', 30))
    assert background.responses == [('A', 20), ('E', 22), ('A', 30)]
    with pytest.raises(OSException, match='same time .E.'):
        buffer.start(Collection('BE', 40, None, 1))
    buffer.end(background)
    buffer.start(Collection('BE', 60, None, 1))


def test_one_response_when_another_button_follows():
    """A real, quick release, and B just after it: the item of one response
    takes the release, B is early for the next item.
    """
    buffer = make_buffer(10)
    collection = Collection('aB', 2, None, 1)
    buffer.start(collection)
    feed(buffer, ('A', 0), ('a', 4), ('B', 6))
    assert not collection.complete
    # An item that ends now has to wait for them, also when it only takes B
    assert buffer.debouncer.held('B') == [4 * MS]
    assert buffer.debouncer.held('C') == []
    buffer.release(14 * MS)
    assert collection.responses == [('a', 4)] and collection.complete
    buffer.end(collection)
    second = Collection('B', 20, None, 1)
    buffer.start(second)
    assert second.early == [('B', 6)]


def test_bounces_are_counted_per_item():
    buffer = make_buffer(10)
    collection = Collection('A', 0, None, None)
    buffer.start(collection)
    feed(buffer, ('A', 10), ('a', 12), ('A', 13), ('B', 14), ('b', 15),
         ('B', 16))
    assert collection.responses == [('A', 10)] and collection.bounces == 1


class SDL2:
    """SDL's ticks on Linux, and the raw clock behind them."""

    def __init__(self, start, now, split):
        self.start, self.t, self.split = start, now, split

    def now(self):
        self.t += 60
        return self.t

    def time(self):
        self.t += 100
        if not self.split:
            return float((self.t - self.start) // MS)
        seconds = self.t // 10 ** 9 - self.start // 10 ** 9
        ns = self.t % 10 ** 9 - self.start % 10 ** 9
        return float(seconds * 1000 + int(ns / MS))

    def sleep(self, seconds):
        self.t += round(seconds * 10 ** 9)


@pytest.mark.parametrize('split', [True, False])
def test_legacy_clock(monkeypatch, split):
    """Every converted time is what get_ticks() returns at that moment."""
    monkeypatch.setattr(bitsi_clock.LegacyClock, 'name', 'monotonic_raw')
    generator = random.Random(2)
    for i in range(12):
        # Also a start close to a new second
        start = generator.randrange(5 * 10 ** 9, 6 * 10 ** 9) if i > 3 else \
            6 * 10 ** 9 + [-10 ** 5, 10 ** 5, -3 * MS, 4 * MS][i]
        sdl = SDL2(start, start + generator.randrange(10 ** 9, 10 ** 11),
                   split)
        clock = bitsi_clock.LegacyClock(sdl)
        clock.now = sdl.now
        monkeypatch.setattr(bitsi_clock.time, 'sleep', sdl.sleep)
        clock.synchronize()
        wrong = 0
        for _ in range(20000):
            t = generator.randrange(start, start + 10 ** 12)
            sdl.t = t - 100
            wrong += clock.convert(t) != sdl.time()
        # The start is known to about 0.1 us; for a start within 10 ms of a
        # new second the two ways of rounding can't be told apart
        assert wrong < (20 if i > 3 else 250), (i, start, wrong)


def test_psycho_clock_when_interrupted(monkeypatch):
    """The process is interrupted between the reads of the two clocks: it
    still finds the clock that PsychoPy reads.
    """
    reads = []

    def get_time():
        t = time.time()
        reads.append(t)
        if len(reads) % 5 != 0:
            time.sleep(0.003)
        return t
    clock = types.SimpleNamespace(getTime=get_time, havePTB=True)
    psychopy = types.ModuleType('psychopy')
    psychopy.clock = clock
    monkeypatch.setitem(sys.modules, 'psychopy', psychopy)
    made = bitsi_clock.PsychoClock(
        types.SimpleNamespace(time=lambda: time.time() * 1000))
    assert made.name == 'realtime'
