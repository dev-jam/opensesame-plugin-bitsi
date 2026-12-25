# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""The I/O process with a fake box, without OpenSesame's experiment."""

import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest
import serial
from fake_box import FakeBox
from libopensesame.exceptions import OSException
from opensesame_plugins.bitsi import bitsi_child
from opensesame_plugins.bitsi.bitsi_clock import BitsiClock
from opensesame_plugins.bitsi.bitsi_io import Bitsi


class PlainClock(BitsiClock):
    """The performance counter in ms: the clock of the fake box."""

    def __init__(self):
        super().__init__(self)

    def time(self):
        return time.perf_counter_ns() / 10 ** 6

    def synchronize(self):
        pass

    def convert(self, t):
        return t / 10 ** 6


clock = PlainClock()


@pytest.fixture
def make():
    made = []

    def make(debounce_time=10, id_timeout=1.5, **kwargs):
        box = FakeBox(**kwargs)
        made.append(box)
        bitsi = Bitsi(clock, box.port, id_timeout=id_timeout,
                      debounce_time=debounce_time)
        made.append(bitsi)
        return box, bitsi
    yield make
    for thing in reversed(made):
        thing.close()


def later(delay, function, *args):
    thread = threading.Timer(delay, function, args)
    thread.start()
    return thread


def port_is_free(port, within=2):
    end = time.monotonic() + within
    while time.monotonic() < end:
        try:
            serial.Serial(port, exclusive=True).close()
            return True
        except OSError:
            time.sleep(0.01)
    return False


@pytest.mark.parametrize('firmware', [2018, 2014])
@pytest.mark.parametrize('mode', ['extended', 'simple'])
def test_start(make, firmware, mode):
    box, bitsi = make(firmware=firmware, mode=mode, id_timeout=2)
    assert bitsi.id_string == box.id_string.decode().strip()
    assert box.starts == 1


def test_running_box_is_restarted(make):
    box, bitsi = make(running=True, id_timeout=1.5)
    assert box.starts == 1 and bitsi.id_string, box.starts
    bitsi.write(b'M\x05')
    time.sleep(0.05)
    assert [value for _, value in box.markers] == [5]


def test_no_id_string(make):
    box, bitsi = make(id_string=b'', id_timeout=0.6)
    assert bitsi.id_string is None
    bitsi.write(b'M\x05')


def test_id_string_after_a_button(make):
    box, bitsi = make(id_string=b'AaBITSI_extend mode, Ready! w:2018\r\n')
    assert bitsi.id_string == 'BITSI_extend mode, Ready! w:2018'


def test_response_time(make):
    box, bitsi = make()
    onset = clock.time()
    later(0.1, box.press, 'A')
    collection = bitsi.collect('AB', onset, 1000)
    bitsi.finish(collection)
    (character, t), = collection.responses
    sent = next(t for t, data in box.sent if data == b'A') / 10 ** 6
    assert character == 'A' and -0.01 < t - sent < 5


def test_timeout(make):
    box, bitsi = make()
    onset = clock.time()
    collection = bitsi.collect('A', onset, 100)
    end = bitsi.finish(collection)
    assert collection.responses == []
    assert 100 <= end - onset < 120


def test_every_byte_arrives_in_order(make):
    box, bitsi = make(debounce_time=0)
    collection = bitsi.collect('ABCDEFGHabcdefghSV', clock.time(), None, 5000)
    data = b'ABCDEFGHabcdefghSV' * 300
    for i in range(0, 5000, 100):
        box.send(data[i:i + 100])
        if i % 500 == 0:
            bitsi.write(b'M\x01')
    bitsi.finish(collection)
    got = ''.join(character for character, _ in collection.responses)
    assert got == data[:5000].decode()
    times = [t for _, t in collection.responses]
    assert times == sorted(times)


def test_markers(make):
    box, bitsi = make()
    times = [bitsi.write(bytes([ord('M'), i])) for i in range(256)]
    time.sleep(0.05)
    assert [value for _, value in box.markers] == list(range(256))
    assert box.ignored == b''
    delays = sorted(t / 10 ** 6 - sent
                    for (t, _), sent in zip(box.markers, times))
    assert delays[0] >= 0 and delays[128] < 2


@pytest.mark.parametrize('firmware', [2018, 2014])
def test_analog_in(make, firmware):
    box, bitsi = make(firmware=firmware)
    background = bitsi.collect('A', clock.time(), None, None)
    assert [bitsi.analog_in(i) for i in (1, 2, 3, 4)] == [0, 1023, 5, 77]
    box.press('A')
    bitsi.finish(background, stop=True)
    assert [character for character, _ in background.responses] == ['A']


def test_analog_in_without_answer(make):
    box, bitsi = make(mode='simple')
    start = clock.time()
    assert bitsi.analog_in(1) is None
    assert 200 <= clock.time() - start < 300


def test_stop_ends_infinite_collection(make):
    box, bitsi = make()
    collection = bitsi.collect('A', clock.time(), None, None)
    for _ in range(3):
        box.press('A', 0.02)
        time.sleep(0.02)
    start = clock.time()
    bitsi.finish(collection, stop=True)
    assert clock.time() - start < 30
    assert len(collection.responses) == 3


def test_bounces(make):
    box, bitsi = make()
    collection = bitsi.collect('Aa', clock.time(), 300, None)
    for data, wait in ((b'A', .003), (b'a', .001), (b'A', .05), (b'a', .003),
                       (b'A', .002), (b'a', 0)):
        box.send(data)
        time.sleep(wait)
    bitsi.finish(collection)
    assert [character for character, _ in collection.responses] == ['A', 'a']
    assert collection.bounces == 2


def test_short_press_is_not_lost(make):
    """Its release is held until it can't be a bounce."""
    box, bitsi = make()
    collection = bitsi.collect('Aa', clock.time(), None, 2)
    later(0.05, box.press, 'A', 0.004)
    bitsi.finish(collection)
    assert [character for character, _ in collection.responses] == ['A', 'a']


def test_unplugged(make):
    box, bitsi = make()
    collection = bitsi.collect('A', clock.time())
    later(0.1, box.unplug)
    with pytest.raises(OSException, match='connection was lost'):
        bitsi.finish(collection)
    with pytest.raises(OSException, match='connection was lost'):
        bitsi.write(b'M\x01')


@pytest.mark.parametrize('when', ['waiting', 'writing'])
def test_process_killed(make, when):
    box, bitsi = make()
    kill = os.kill, bitsi._process.pid, signal.SIGKILL
    with pytest.raises(OSException, match='I/O process stopped'):
        if when == 'waiting':
            later(0.1, *kill)
            bitsi.finish(bitsi.collect('A', clock.time()))
        else:
            kill[0](*kill[1:])
            for _ in range(100):
                bitsi.write(b'M\x01')
    assert port_is_free(box.port)


def test_process_hangs(make):
    box, bitsi = make()
    os.kill(bitsi._process.pid, signal.SIGSTOP)
    with pytest.raises(OSException, match='did not answer'):
        bitsi.write(b'M\x01')
    start = time.monotonic()
    bitsi.close()
    assert time.monotonic() - start < 2.5
    assert port_is_free(box.port)


def test_restart_during_experiment(make, caplog):
    box, bitsi = make(firmware=2014, id_timeout=2)
    collection = bitsi.collect('ACE', clock.time(), 300, None)
    box.send(b'A')
    time.sleep(0.03)
    box.restart()
    box.send(b'C')
    bitsi.finish(collection)
    # None of the letters of the ID string is a response
    assert [character for character, _ in collection.responses] == ['A', 'C']
    assert 'restarted' in caplog.text


@pytest.mark.parametrize('drops', [[0], [0.02], [0.3], [0.02, 0.02]])
def test_box_goes_away_while_it_starts(make, drops):
    """Opened just when a BITSI 2018 restarts, 0.6 s after its port was
    closed: the port opens and then the box disappears (seen in the lab).
    """
    box, bitsi = make(drops=drops)
    assert bitsi.id_string == 'BITSI_extend mode, Ready! w:2018'
    assert box.held == [False] * len(drops)
    bitsi.write(b'M\x05')
    time.sleep(0.05)
    assert [value for _, value in box.markers] == [5]
    collection = bitsi.collect('A', clock.time(), 300)
    box.send(b'A')
    bitsi.finish(collection)
    assert len(collection.responses) == 1


def test_experiment_is_busy_when_the_box_goes_away(monkeypatch, make):
    """The port is closed at once, not when the experiment process reacts."""
    synchronize = clock.synchronize
    monkeypatch.setattr(clock, 'synchronize',
                        lambda: (time.sleep(1), synchronize()))
    box, _ = make(drops=[0.02])
    assert box.held == [False]


def test_killed_while_opening(tmp_path):
    """The I/O process ends at once when the experiment is killed while the
    box is gone, and doesn't open the port later.
    """
    settings = {'device': str(tmp_path / 'ttyACM0'), 'serial_number': None,
                'open_timeout': 5, 'clock': 'perf_counter',
                'sys_path': sys.path}
    process = subprocess.Popen(
        [sys.executable, bitsi_child.__file__, json.dumps(settings)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    process.stdout.read(1)
    time.sleep(0.3)
    process.stdin.close()
    start = time.monotonic()
    process.wait(10)
    process.stdout.close()
    assert time.monotonic() - start < 0.5


def test_box_keeps_going_away(make):
    with pytest.raises(OSException, match='connection was lost'):
        make(drops=[0.02] * 20)


def test_box_goes_away_during_experiment(make):
    """Not opened again: markers and responses would be missing."""
    box, bitsi = make()
    box.unplug()
    time.sleep(0.2)
    with pytest.raises(OSException, match='connection was lost'):
        bitsi.collect('A', clock.time(), 300)
        bitsi.write(b'M\x05')


def test_close(make):
    for _ in range(3):
        box, bitsi = make()
        start = time.monotonic()
        bitsi.close()
        assert time.monotonic() - start < 0.5
        assert bitsi._process.returncode == 0
        assert port_is_free(box.port)
        with pytest.raises(OSException, match='closed'):
            bitsi.write(b'M\x01')


def test_port_that_does_not_exist():
    with pytest.raises(OSException, match='Could not open the port.*'
                       'Serial ports of this computer: '):
        Bitsi(clock, '/dev/no_such_port')


def test_port_in_use(make):
    box, bitsi = make()
    with pytest.raises(OSException, match='exclusively lock'):
        Bitsi(clock, box.port)
    bitsi.write(b'M\x01')
