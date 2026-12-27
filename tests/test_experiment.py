# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Whole experiments, run by OpenSesame with a fake box.

BACKENDS in the environment (default: legacy) chooses the backends, e.g.
BACKENDS=legacy,psycho. psycho and xpyriment need an X server (xvfb-run), and
xpyriment SDL_VIDEODRIVER=x11.
"""

import csv
import os
import subprocess
import sys
import threading
import time
from statistics import median

import pytest
from fake_box import FakeBox
from test_io import port_is_free

FOLDER = os.path.dirname(os.path.abspath(__file__))
BACKENDS = os.environ.get('BACKENDS', 'legacy').split(',')
TIMEOUT = 50


def block(kind, name, **settings):
    return f'define {kind} {name}\n' + ''.join(
        f'\tset {key} {value if isinstance(value, int) else repr(str(value))}'
        .replace("'", '"') + '\n' for key, value in settings.items())


def collect(name, background=False, **settings):
    return block('bitsi_collect_buttons', name, run_in_background=(
        'yes' if background else 'no'), **settings)


def end_item(name, action='wait'):
    return block('bitsi_collect_buttons_end', name, action=action)


def inline(name, code, phase='run'):
    lines = ''.join(f'\t{line}\n' for line in code.strip().splitlines())
    return (f'define inline_script {name}\n\t___{phase}__\n{lines}'
            f'\t__end__\n')


def script(backend, sequence, items, repeat=1, **init):
    """An experiment: init, then a loop over the sequence with a logger."""
    # The sampler of psycho needs another package
    text = (f'version 4.0\nset start experiment\nset width 640\n'
            f'set height 480\nset canvas_backend {backend}\n'
            f'set sampler_backend legacy\n')
    text += block('bitsi_init', 'init', **init)
    text += (f'define loop loop\n\tset repeat {repeat}\n\tset order '
             f'sequential\n\tset item trial\n\tset cycles 1\n'
             f'\tsetcycle 0 cycle 1\n\trun trial\n')
    text += 'define sequence experiment\n\trun init always\n' \
        '\trun loop always\n'
    text += 'define sequence trial\n' + ''.join(
        f'\trun {name} always\n' for name in sequence.split()) \
        + '\trun logger always\n'
    text += 'define logger logger\n\tset auto_log yes\n'
    return text + '\n'.join(items)


class Run:

    def __init__(self, folder, text):
        path = os.path.join(folder, 'script.opensesame')
        self.log = os.path.join(folder, 'log.csv')
        with open(path, 'w') as f:
            f.write(text)
        self.output = open(os.path.join(folder, 'output.txt'), 'w+')
        self.process = subprocess.Popen(
            [sys.executable, os.path.join(FOLDER, 'run_experiment.py'), path,
             self.log], stdout=self.output, stderr=subprocess.STDOUT,
            env={'SDL_VIDEODRIVER': 'dummy', 'SDL_AUDIODRIVER': 'dummy',
                 **os.environ})

    def wait(self):
        """Returns the output and the rows of the log file."""
        try:
            self.process.wait(TIMEOUT)
        finally:
            self.process.kill()
        self.output.seek(0)
        output = self.output.read()
        rows = []
        if os.path.exists(self.log):
            with open(self.log, encoding='utf-8-sig') as f:
                rows = list(csv.DictReader(f))
        return output, rows


@pytest.fixture(params=BACKENDS)
def backend(request):
    return request.param


@pytest.fixture
def box():
    box = FakeBox()
    yield box
    box.close()


def press_on_marker(box, value, delay, *presses, times=1):
    """Presses after each marker of this value, as a participant would."""
    def run():
        seen = 0
        end = time.monotonic() + TIMEOUT
        while time.monotonic() < end and not box._stop.is_set():
            markers = [t for t, marker in box.markers if marker == value]
            if len(markers) > seen:
                seen += 1
                time.sleep(delay)
                for button, duration in presses:
                    box.press(button, duration)
                    time.sleep(0.02)
                if seen == times:
                    return
            time.sleep(0.0005)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def run(tmp_path, backend, box, sequence, items, **init):
    if box is not None:
        init.setdefault('port', box.port)
    text = script(backend, sequence, items, **init)
    return Run(str(tmp_path), text).wait()


TRIGGER = block('bitsi_send_trigger', 'trigger', value=7)


def test_foreground(tmp_path, backend, box):
    press_on_marker(box, 7, 0.2, ('B', 0.05), ('A', 0.05), times=3)
    output, rows = run(
        tmp_path, backend, box, 'trigger collect',
        [TRIGGER, collect('collect', allowed_responses='A;a',
                          correct_response='A', timeout=2000,
                          number_of_responses=2)], repeat=3)
    assert len(rows) == 3, output
    # When the box really sent them (ms): its thread can be late
    onsets = [t / 1e6 for t, value in box.markers if value == 7]
    presses, releases = ([t / 1e6 for t, data in box.sent if data == button]
                         for button in (b'A', b'a'))
    for i, row in enumerate(rows):
        assert row['response_collect'] == 'A', output
        assert row['responses_collect'] == 'A;a'
        assert row['correct_collect'] == '1'
        assert float(row['response_time_collect']) == \
            pytest.approx(presses[i] - onsets[i], abs=8)
        t1, t2 = map(float, row['time_responses_collect'].split(';'))
        assert float(row['time_response_collect']) == pytest.approx(t1)
        assert t2 - t1 == pytest.approx(releases[i] - presses[i], abs=8)
        assert t1 - float(row['time_collect']) == \
            pytest.approx(float(row['response_time_collect']))
        # The onset of the trigger is when the box got it
        assert float(row['time_trigger']) <= float(row['time_collect'])
    assert float(rows[-1]['acc']) == 100 and rows[-1]['total_responses'] == '3'
    assert rows[0]['bitsi_id_string'] == 'BITSI_extend mode, Ready! w:2018'
    assert port_is_free(box.port)


def test_timeout_and_early(tmp_path, backend, box):
    """A press between two items is early for the second one."""
    press_on_marker(box, 7, 0.1, ('A', 0.05))
    output, rows = run(
        tmp_path, backend, box, 'first trigger wait second',
        [TRIGGER,
         collect('first', timeout=50),
         block('advanced_delay', 'wait', duration=300),
         collect('second', timeout=100, allowed_responses='A',
                 correct_response='None')])
    row, = rows
    assert row['response_first'] == row['early_responses_first'] == 'None'
    assert row['response_second'] == 'None' and row['correct_second'] == '1'
    assert row['early_responses_second'] == 'A', output
    assert float(row['time_early_responses_second']) < \
        float(row['time_second'])
    assert 100 <= float(row['response_time_second']) < 115


@pytest.mark.parametrize('action', ['wait', 'stop'])
def test_background(tmp_path, backend, box, action):
    """The main thread is busy while the presses come in."""
    press_on_marker(box, 7, 0.1, ('A', 0.05), ('B', 0.05), times=3)
    timeout = 500 if action == 'wait' else 'infinite'
    output, rows = run(
        tmp_path, backend, box, 'start trigger busy end',
        [TRIGGER,
         collect('start', True, timeout=timeout,
                 number_of_responses='infinite'),
         inline('busy', 'import time\nend = time.time() + .4\n'
                'while time.time() < end:\n\tclock.sleep(15)'),
         end_item('end', action)], repeat=3)
    assert len(rows) == 3, output
    pressed = [t for t, data in box.sent if len(data) == 1]
    logged = []
    for row in rows:
        assert row['responses_start'] == 'A;a;B;b', output
        logged += map(float, row['time_responses_start'].split(';'))
        if action == 'wait':
            duration = float(row['time_logger']) - float(row['time_start'])
            assert 500 <= duration < 520
    # The same differences as when the box sent them. This isn't a measurement:
    # on a busy computer some were 8 ms off. Stamped in the experiment process,
    # they typically were 3 to 10 ms off, and the worst 25 ms or more
    errors = [t - (p / 10 ** 6) for t, p in zip(logged, pressed)]
    middle = median(errors)
    assert median(abs(error - middle) for error in errors) < 2, errors
    assert max(errors) - min(errors) < 16, errors


def test_settings_from_variables(tmp_path, backend, box):
    """The mode of the item changes: in the background in the first cycle,
    in the foreground in the second, where the end item has nothing to end.
    """
    press_on_marker(box, 7, 0.1, ('A', 0.05), times=2)
    output, rows = run(
        tmp_path, backend, box, 'mode trigger collect wait end', [
            # count_trial starts at 0
            inline('mode', 'var.bg = "no" if var.count_trial else "yes"\n'
                   'var.act = "stop"', phase='prepare'),
            TRIGGER,
            block('bitsi_collect_buttons', 'collect', timeout=300,
                  number_of_responses=1, run_in_background='[bg]'),
            inline('wait', 'clock.sleep(200 if var.bg == "yes" else 0)'),
            end_item('end', '[act]')], repeat=2)
    row, = rows
    assert row['bg'] == 'yes' and row['response_collect'] == 'A', output
    assert "'end' has nothing to stop" in output, output


OLD_TYPES = '''
define bitsi_collect_buttons_fg fg
\tset timeout 50
define bitsi_collect_buttons_bg_start start
\tset timeout 5000
\tset number_of_responses infinite
define bitsi_collect_buttons_bg_stop stop
define bitsi_collect_buttons_bg_start start2
\tset timeout 300
define bitsi_collect_buttons_bg_wait wait
'''


def test_old_item_types(tmp_path, box):
    """Experiments made before 2.0.0 run as before, and are saved with the
    new item types.
    """
    output, rows = run(
        tmp_path, 'legacy', box, 'fg start stop start2 wait save',
        [OLD_TYPES, inline('save', 'var.saved = exp.to_string()'
                           '.replace("\\n", "|").replace("\\t", "")')])
    row, = rows
    times = {name: int(row[f'time_{name}']) for name in (
        'fg', 'start', 'stop', 'start2', 'wait', 'save')}
    assert times['start'] - times['fg'] >= 50, output
    # The background items let the next item start, and stop ends the first
    assert times['wait'] - times['start'] < 250, output
    assert times['save'] - times['start2'] >= 300, output
    for new, name, setting in (
            ('collect_buttons', 'fg', 'run_in_background no'),
            ('collect_buttons', 'start', 'run_in_background yes'),
            ('collect_buttons_end', 'stop', 'action stop'),
            ('collect_buttons_end', 'wait', 'action wait')):
        item = row['saved'].split(f'define bitsi_{new} {name}|')[1]
        assert f'set {setting}|' in item.split('|define ')[0], item


def test_background_timeout_long_ago(tmp_path, backend, box):
    """The response time of a timeout is the timeout, not when the wait item
    ran.
    """
    output, rows = run(
        tmp_path, backend, box, 'start busy wait',
        [collect('start', True, timeout=200),
         block('advanced_delay', 'busy', duration=600),
         end_item('wait')])
    row, = rows
    assert row['response_start'] == 'None', output
    assert float(row['response_time_start']) == pytest.approx(200)
    assert float(row['time_response_start']) == \
        pytest.approx(float(row['time_start']) + 200)
    assert float(row['avg_rt']) == pytest.approx(200)


def test_foreground_during_background(tmp_path, backend, box):
    press_on_marker(box, 7, 0.1, ('A', 0.03), ('B', 0.03), ('E', 0.03))
    output, rows = run(
        tmp_path, backend, box, 'start trigger collect wait',
        [TRIGGER,
         collect('start', True, timeout=5000, allowed_responses='A;E',
                 number_of_responses=2),
         collect('collect', allowed_responses='B'),
         end_item('wait')])
    row, = rows
    assert row['responses_start'] == 'A;E' and row['responses_collect'] == 'B'


def test_wait_in_a_later_loop(tmp_path, backend, box):
    press_on_marker(box, 7, 0.05, ('A', 0.03))
    text = script(backend, 'wait', [
        TRIGGER, collect('start', True), end_item('wait')], port=box.port)
    text = text.replace('\trun loop always\n', '\trun start always\n'
                        '\trun trigger always\n\trun loop always\n')
    output, rows = Run(str(tmp_path), text).wait()
    assert rows[0]['response_start'] == 'A', output


def test_wait_in_the_next_cycle(tmp_path, backend, box):
    """The start item is prepared again before the wait item runs: each
    response is scored with the correct response of its own cycle.
    """
    press_on_marker(box, 7, 0.05, ('A', 0.03), times=4)
    text = script(backend, 'wait start trigger', [
        TRIGGER, collect('start', True, allowed_responses='A',
                         correct_response='{correct_button}'),
        end_item('wait')], port=box.port)
    text = text.replace('\trun wait always\n',
                        '\trun wait "[count_trial] > 0"\n')
    text = text.replace('\tset cycles 1\n\tsetcycle 0 cycle 1\n',
                        '\tset cycles 4\n' + ''.join(
                            f'\tsetcycle {i} correct_button {button}\n'
                            for i, button in enumerate('ABBA')))
    output, rows = Run(str(tmp_path), text).wait()
    assert len(rows) == 4, output
    # Logged one cycle later
    assert [row['response_start'] for row in rows[1:]] == ['A'] * 3
    assert [row['correct_start'] for row in rows[1:]] == ['1', '0', '0']
    assert all(0 < float(row['response_time_start']) < 1000
               for row in rows[1:])


def test_triggers_and_control(tmp_path, backend, box):
    items = [block('bitsi_send_trigger', 'pulse', value=200, pulse_mode='yes',
                   pulse_time=30)]
    names = ['pulse']
    for i, (command, value) in enumerate([
            ('Marker Out', 9), ('Pulse Time', 20), ('Pulse Out', 11),
            ('Analog In 2', 0), ('Analog Out 1', 128), ('Tone', 5),
            ('LEDs Output', 0), ('Detect Sound', 0), ('Marker Out', 0)]):
        items.append(block('bitsi_send_control', f'c{i}', command=command,
                           command_value=value))
        names.append(f'c{i}')
    output, rows = run(tmp_path, backend, box, ' '.join(names), items)
    row, = rows
    assert [value for _, value in box.markers][:4] == [200, 0, 9, 11], output
    assert 0 in [value for _, value in box.markers][4:]
    pulse = (box.markers[1][0] - box.markers[0][0]) / 10 ** 6
    # By the thread of the fake box: on a busy computer 28 to 42 ms was seen
    assert 20 < pulse < 50
    assert row['analog_in_c3'] == '1023'
    assert box.commands == ['X20', 'A2', 'Y128', 'T', 'LO', 'DS']
    assert box.ignored == b''


def test_simple_mode(tmp_path, backend):
    box = FakeBox(mode='simple')
    try:
        output, rows = run(tmp_path, backend, box, 'trigger', [TRIGGER],
                           extended_mode='no')
        assert len(rows) == 1, output
        assert [value for _, value in box.markers] == [7]
        output, rows = run(tmp_path, backend, box, 'trigger', [TRIGGER])
        assert 'Expected' in output and 'is in simple mode' in output
        assert port_is_free(box.port)
    finally:
        box.close()


def test_old_firmware(tmp_path, backend):
    box = FakeBox(firmware=2014)
    try:
        output, _ = run(tmp_path, backend, box, 'pulse', [
            block('bitsi_send_control', 'pulse', command='Pulse Out',
                  command_value=1)])
        assert 'needs newer buttonbox firmware' in output
    finally:
        box.close()


ERRORS = [
    ('x', [collect('x', allowed_responses='A;Q')],
     "Allowed responses: 'Q' is not a response of the BITSI"),
    ('x', [collect('x', correct_response='AB')],
     "Correct response: 'AB' is not a response"),
    ('x', [collect('x', allowed_responses='A;')], "'' is not a resp"),
    ('x', [collect('x', timeout=0)], 'should be more than 0 ms'),
    ('x', [collect('x', number_of_responses='infinite')],
     'would wait forever'),
    ('x', [collect('x', number_of_responses=0)], '1 or more'),
    ('x', [end_item('x')], 'has nothing to wait for'),
    ('x', [end_item('x', 'stop')], 'has nothing to stop'),
    ('x', [end_item('x', 'pause')], "Action should be 'wait' or 'stop'"),
    ('x', [block('bitsi_collect_buttons', 'x', run_in_background='maybe')],
     "Run in the background should be 'yes' or 'no', not 'maybe'"),
    ('s x', [collect('s', True, timeout=10), collect('x', True)],
     "'s' still collects buttons"),
    ('x', [block('bitsi_send_trigger', 'x', value=256)], 'from 0 to 255'),
    ('x', [block('bitsi_send_trigger', 'x', value='a')], "not 'a'"),
    ('x', [block('bitsi_send_trigger', 'x', pulse_mode='Yes')],
     "Enable Pulse Mode should be 'yes' or 'no'"),
    ('x', [block('bitsi_send_trigger', 'x', pulse_mode='yes', pulse_time=-1)],
     'Pulse time should be'),
    ('x', [block('bitsi_send_control', 'x', command='Marker Out',
                 command_value=1000)], 'Command value should be'),
    ('x', [block('bitsi_send_control', 'x', command='Marker')],
     "Unknown command 'Marker'"),
    ('x', [block('bitsi_init', 'x')], 'only one instance'),
]


@pytest.mark.parametrize('sequence, items, error', ERRORS)
def test_errors_in_dummy_mode(tmp_path, sequence, items, error):
    output, _ = run(tmp_path, 'legacy', None, sequence, items,
                    dummy_mode='yes')
    assert 'Expected' in output and error in output, output


@pytest.mark.parametrize('init, error', [
    (dict(debounce_time=101), 'Debounce time should be'),
    (dict(debounce_time='x'), 'Debounce time should be'),
    (dict(dummy_mode='maybe'), 'Dummy Mode should be'),
    (dict(wrong_port_settings='x'), 'Wrong port settings should be'),
    (dict(id='COM3'), 'Use Port for a port name'),
    (dict(id=-1), 'Device id should be'),
    (dict(port='/dev/no_such_port'), 'Could not open the port'),
    (dict(), 'Could not find the BITSI'),
])
def test_errors_of_init(tmp_path, init, error):
    output, _ = run(tmp_path, 'legacy', None, '', [], **init)
    assert 'Expected' in output and error in output, output


def test_overlap(tmp_path, box):
    output, _ = run(tmp_path, 'legacy', box, 's x', [
        collect('s', True, allowed_responses='A;B'),
        collect('x', allowed_responses='B;C', timeout=100)])
    assert 'same time (B)' in output, output
    assert port_is_free(box.port)


def test_wait_without_end(tmp_path, box):
    output, _ = run(tmp_path, 'legacy', box, 's x', [
        collect('s', True, number_of_responses='infinite'), end_item('x')])
    assert "'x' would wait forever" in output, output


def test_no_init(tmp_path):
    text = script('legacy', 'x', [collect('x')]).replace(
        '\trun init always\n', '')
    output, _ = Run(str(tmp_path), text).wait()
    assert 'You should have one instance of `bitsi_init`' in output


def test_forgotten_wait(tmp_path, box):
    output, rows = run(tmp_path, 'legacy', box, 's', [collect('s', True)])
    assert len(rows) == 1 and "'s' was still collecting" in output


def test_dummy_mode(tmp_path):
    """Without a box and without keys: timeouts, and nothing is sent."""
    output, rows = run(
        tmp_path, 'legacy', None, 'collect s w trigger control', [
            collect('collect', timeout=50), TRIGGER,
            collect('s', True, timeout=50), end_item('w'),
            block('bitsi_send_control', 'control', command='Analog In 1')],
        dummy_mode='yes')
    row, = rows
    assert row['response_collect'] == row['response_s'] == 'None', output
    assert row['analog_in_control'] == row['bitsi_port'] == 'NA'


def test_dummy_mode_keys(tmp_path):
    """Without allowed responses only the keys of the box count."""
    output, rows = run(
        tmp_path, 'legacy', None, 'press collect', [
            inline('press', 'import threading, pygame\n'
                   'for delay, key in (.3, "x"), (.5, "b"):\n'
                   '\tevent = pygame.event.Event(pygame.KEYDOWN, '
                   'key=ord(key), unicode=key, mod=0)\n'
                   '\tthreading.Timer(delay, pygame.event.post, '
                   '[event]).start()'),
            collect('collect', timeout=5000)],
        dummy_mode='yes')
    assert rows[0]['response_collect'] == 'b', output


def test_kill(tmp_path, box):
    """OpenSesame's Kill button (SIGKILL): no cleanup runs."""
    text = script('legacy', 'trigger collect',
                  [TRIGGER, collect('collect')], port=box.port)
    experiment = Run(str(tmp_path), text)
    end = time.monotonic() + TIMEOUT
    while not box.markers and time.monotonic() < end:
        time.sleep(0.01)
    experiment.process.kill()
    assert port_is_free(box.port, within=2)


def test_unplugged(tmp_path, box):
    text = script('legacy', 'trigger collect',
                  [TRIGGER, collect('collect')], port=box.port)
    experiment = Run(str(tmp_path), text)
    while not box.markers:
        time.sleep(0.01)
    time.sleep(0.1)
    box.unplug()
    output, _ = experiment.wait()
    assert 'Expected' in output and 'connection was lost' in output
    assert 'run phase of item collect' in output
