# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Finding the port and its settings, with a fake registry and fake USB
devices, and how the I/O process is started on Windows.
"""

import subprocess
import sys
import time
import types

import pytest
from libopensesame.exceptions import OSException
from opensesame_plugins.bitsi import bitsi_io, bitsi_port
from opensesame_plugins.bitsi.bitsi_init import bitsi_init
from serial.tools import list_ports, list_ports_common

ENUM = r'SYSTEM\CurrentControlSet\Enum'
SERVICES = r'SYSTEM\CurrentControlSet\Services'
TEENSY = 0x16C0, 0x0483
FTDI = 0x0403, 0x6001


class Registry(types.ModuleType):
    """winreg with a dict: {path: {name: value}}."""

    HKEY_LOCAL_MACHINE = ''

    class Key(str):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def __init__(self, keys):
        super().__init__('winreg')
        self.keys = keys

    def OpenKey(self, key, name):
        path = f'{key}\\{name}' if key else name
        if not any(k == path or k.startswith(path + '\\') for k in self.keys):
            raise FileNotFoundError(path)
        return self.Key(path)

    def _children(self, key):
        return sorted({k[len(key) + 1:].split('\\')[0] for k in self.keys
                       if k.startswith(key + '\\')})

    def EnumKey(self, key, i):
        return self._children(key)[i]

    def QueryInfoKey(self, key):
        return len(self._children(key)), len(self.keys.get(key, ())), 0

    def EnumValue(self, key, i):
        return (*list(self.keys[key].items())[i], 1)

    def QueryValueEx(self, key, name):
        try:
            return self.keys[key][name], 1
        except KeyError:
            raise FileNotFoundError(name) from None


def port(device, ids, serial_number, description='USB Serial Device'):
    info = list_ports_common.ListPortInfo(device, skip_link_detection=True)
    info.vid, info.pid = ids
    info.serial_number = serial_number
    info.description = f'{description} ({device})'
    return info


def teensy_keys(serial_number, com, **settings):
    path = rf'{ENUM}\USB\VID_16C0&PID_0483\{serial_number}'
    return {path: {'Service': 'usbser'},
            path + r'\Device Parameters': {'PortName': com, **settings}}


def ftdi_keys(serial_number, com, size, **settings):
    path = rf'{ENUM}\FTDIBUS\VID_0403+PID_6001+{serial_number}\0000'
    config = bytes([0, 0, size // 64 - 1, size // 64 - 1])
    return {path: {'Service': 'FTSER2K'},
            path + r'\Device Parameters': {
                'PortName': com, 'ConfigData': config, **settings}}


GOOD_FIFO = dict(ForceFifoEnable=0, RxFIFO=1, TxFIFO=1)
GOOD_FTDI = dict(size=64, LatencyTimer=1, MinReadTimeout=0,
                 MinWriteTimeout=0)


@pytest.fixture
def windows(monkeypatch):
    def set_up(ports, keys):
        monkeypatch.setattr(sys, 'platform', 'win32')
        monkeypatch.setitem(sys.modules, 'winreg', Registry(keys))
        monkeypatch.setattr(list_ports, 'comports', lambda: list(ports))
    return set_up


class Init(bitsi_init.BitsiInit):
    """The init item without an experiment."""

    def __init__(self, wrong_port_settings='error', id=None, port=None):
        self.id = id
        self.port = port
        self.verbose = False
        self.wrong_port_settings = wrong_port_settings
        self.logged = {}

    def _log(self, name, value):
        self.logged[name] = 'unknown' if value is None else value


def test_order_of_connection_on_windows(windows):
    ports = [port('COM3', TEENSY, '111'), port('COM4', TEENSY, '222'),
             port('COM5', FTDI, 'AH01A'), port('COM1', (None, None), None),
             port('COM6', (0x1234, 1), 'X')]
    windows(ports, {
        SERVICES + r'\usbser\Enum': {
            'Count': 2, '0': r'USB\VID_16C0&PID_0483\222',
            '1': r'USB\VID_16C0&PID_0483\111'},
        SERVICES + r'\FTDIBUS\Enum': {
            'Count': 1, '0': r'USB\VID_0403&PID_6001\AH01'}})
    assert [info.device for info in bitsi_port.usb_ports()] == \
        ['COM5', 'COM3', 'COM4', 'COM6']
    windows(ports, {ENUM: {}})
    assert len(bitsi_port.usb_ports()) == 4


def test_order_of_connection_on_linux(monkeypatch, tmp_path):
    import os
    ports = []
    for name in 'first', 'second', 'third':
        path = tmp_path / name
        path.write_text('')
        ports.append(port(str(path), TEENSY, name))
        time.sleep(.02)
    # Using a port changes its modification time, not when it was made
    os.utime(tmp_path / 'first', (2e9, 2e9))
    monkeypatch.setattr(list_ports, 'comports', lambda: ports)
    monkeypatch.setattr(
        bitsi_port.os, 'stat',
        lambda path: types.SimpleNamespace(
            st_ctime=['first', 'second', 'third'].index(
                os.path.basename(path))))
    assert [info.serial_number for info in bitsi_port.usb_ports()] == \
        ['third', 'second', 'first']


def test_find_port():
    audio = port('COM7', (0x1234, 1), 'X')
    first, second = port('COM3', TEENSY, '1'), port('COM4', FTDI, '2')
    assert Init()._find_port([audio, first, second]) == 'COM3'
    assert Init(id=2)._find_port([audio, first, second]) == 'COM4'
    for ids, ports, error in ((None, [], 'no USB serial device found'),
                              (None, [audio], 'Other USB serial devices: '
                                              'COM7'),
                              (0, [audio, first], 'is another USB device'),
                              (2, [audio, first], 'with device id 2')):
        with pytest.raises(OSException, match=error):
            Init(id=ids)._find_port(ports)


def test_box_that_restarts_is_awaited(monkeypatch):
    """A BITSI 2018 is gone for a moment after its port was closed."""
    audio, box = port('COM7', (0x1234, 1), 'X'), port('COM3', TEENSY, '1')
    found = [[], [audio], [audio, box]]
    monkeypatch.setattr(
        bitsi_init, 'usb_ports',
        lambda: found.pop(0) if len(found) > 1 else found[0])
    assert Init()._wait_for_port() == 'COM3'
    found[:] = [[], [audio], [box, audio]]
    assert Init(id=0)._wait_for_port() == 'COM3'
    monkeypatch.setattr(
        list_ports, 'comports',
        lambda: found.pop(0) if len(found) > 1 else found[0])
    found[:] = [[], [audio], [box, audio]]
    assert Init(port='COM3')._wait_for_port() == 'COM3'
    assert found == [[box, audio]]
    found[:] = [[audio]]
    start = time.monotonic()
    with pytest.raises(OSException, match='Could not find the BITSI'):
        Init()._wait_for_port()
    assert 1.5 < time.monotonic() - start < 4


def test_two_devices_with_one_name(windows):
    windows([port('COM3', TEENSY, '1'), port('COM3', FTDI, '2'),
             port('COM4', FTDI, '3')], {})
    init = Init()
    init._check_port_name('COM4')
    with pytest.raises(OSException, match='More than one device has the port '
                                          'name COM3'):
        init._check_port_name('COM3')


@pytest.mark.parametrize('ports_of_drivers, error', [
    # The box got another number, its drivers still have the old one
    ({r'\Device\Serial0': 'COM1', r'\Device\USBSER000': 'COM5'},
     'Windows shows the BITSI as COM3'),
    ({r'\Device\USBSER000': 'COM3'}, 'could not open'),
    (None, 'could not open')])
def test_port_that_only_has_a_name(monkeypatch, windows, ports_of_drivers,
                                   error):
    keys = teensy_keys('1', 'COM3', **GOOD_FIFO)
    if ports_of_drivers is not None:
        keys[r'HARDWARE\DEVICEMAP\SERIALCOMM'] = ports_of_drivers
    windows([port('COM3', TEENSY, '1')], keys)

    def fail(*args, **kwargs):
        raise OSException('could not open')
    monkeypatch.setattr(bitsi_init, 'Bitsi', fail)
    monkeypatch.setattr(bitsi_init, 'make_clock', lambda experiment: None)
    init = Init(port='COM3')
    init.experiment = None
    init.debounce_time = 10
    with pytest.raises(OSException, match=error):
        init._open()


@pytest.mark.parametrize('com, settings, status, texts', [
    ('COM4', GOOD_FIFO, 'correct', []),
    ('COM12', GOOD_FIFO, 'incorrect', ['Port: COM12 (incorrect)']),
    ('COM4', {}, 'incorrect', ['Use FIFO buffers: on (incorrect)',
                               'Receive Buffer: 14 (incorrect)',
                               'Transmit Buffer: 16 (incorrect)',
                               'Port: COM4 (correct)', 'the order is']),
    ('COM4', dict(GOOD_FIFO, RxFIFO=8), 'incorrect',
     ['Receive Buffer: 8 (incorrect)', 'Transmit Buffer: Low (1) (correct)']),
])
def test_settings_2018_on_windows(windows, com, settings, status, texts):
    # A box that was connected before had the same port name
    windows([port(com, TEENSY, '222')],
            {**teensy_keys('111', com), **teensy_keys('222', com, **settings)})
    init = Init()
    if status == 'correct':
        init._check_port_settings(com)
    else:
        with pytest.raises(OSException) as error:
            init._check_port_settings(com)
        for text in texts:
            assert text in str(error.value)
        Init('warning')._check_port_settings(com)
    assert init.logged['port_settings'] == status
    assert init.logged['type'] == 'BITSI 2018'
    assert init.logged['driver'] == 'usbser'


@pytest.mark.parametrize('settings, wrong', [
    (GOOD_FTDI, None),
    (dict(GOOD_FTDI, LatencyTimer=16), 'Latency Timer (msec): 16 (incorr'),
    (dict(GOOD_FTDI, size=4096), 'Receive (Bytes): 4096 (incorrect)'),
    (dict(GOOD_FTDI, MinReadTimeout=5), 'Read Timeout (msec): 5 (incorr'),
])
def test_settings_2015_on_windows(windows, settings, wrong):
    windows([port('COM4', FTDI, 'AH01A', 'USB Serial Port')],
            ftdi_keys('AH01A', 'COM4', **settings))
    init = Init()
    if wrong is None:
        init._check_port_settings('COM4')
        assert init.logged['latency_timer'] == 1
        assert init.logged['receive_bytes'] == 64
    else:
        with pytest.raises(OSException) as error:
            init._check_port_settings('COM4')
        assert wrong in str(error.value)
    assert init.logged['driver'] == 'FTSER2K'


def test_unread_settings_are_a_warning(windows, caplog):
    windows([port('COM4', TEENSY, '222')], {ENUM: {}})
    init = Init()
    init._check_port_settings('COM4')
    assert init.logged['port_settings'] == 'unknown'
    assert 'Could not read the port settings' in caplog.text


@pytest.mark.parametrize('latency, status', [
    ('1\n', 'correct'), ('16\n', 'incorrect'), (None, 'unknown')])
def test_latency_timer_on_linux(monkeypatch, tmp_path, latency, status):
    monkeypatch.setattr(bitsi_port, 'SYSFS_USB_SERIAL', str(tmp_path))
    monkeypatch.setattr(list_ports, 'comports',
                        lambda: [port('/dev/ttyUSB7', FTDI, 'AH01A')])
    if latency is not None:
        (tmp_path / 'ttyUSB7').mkdir()
        (tmp_path / 'ttyUSB7' / 'latency_timer').write_text(latency)
    init = Init()
    if status == 'incorrect':
        with pytest.raises(OSException, match='16 .incorrect'):
            init._check_port_settings('/dev/ttyUSB7')
    else:
        init._check_port_settings('/dev/ttyUSB7')
    assert init.logged['port_settings'] == status
    assert init.logged['type'] == 'BITSI 2015'


@pytest.mark.parametrize('running, ignored, value', [
    (False, False, 'not running'), (True, True, 'does not use the box'),
    (True, False, 'may use the box')])
def test_modem_manager(monkeypatch, tmp_path, caplog, running, ignored,
                       value):
    proc = tmp_path / 'proc' / '42'
    proc.mkdir(parents=True)
    (proc / 'comm').write_text('ModemManager\n' if running else 'bash\n')
    interface = tmp_path / 'usb1' / '1-1'
    tty = interface / 'tty' / 'ttyACM7'
    tty.mkdir(parents=True)
    (interface / 'bInterfaceProtocol').write_text('01\n')
    (tty / 'dev').write_text('166:7\n')
    (tmp_path / 'class').mkdir()
    (tmp_path / 'class' / 'ttyACM7').symlink_to(tty)
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'c166:7').write_text(
        'E:ID_MM_DEVICE_IGNORE=1\n' if ignored else 'E:X=1\n')
    monkeypatch.setattr(bitsi_port, 'PROC', str(tmp_path / 'proc'))
    monkeypatch.setattr(bitsi_port, 'SYSFS_TTY', str(tmp_path / 'class'))
    monkeypatch.setattr(bitsi_port, 'UDEV_DATA', str(data))
    monkeypatch.setattr(list_ports, 'comports',
                        lambda: [port('/dev/ttyACM7', TEENSY, '1')])
    init = Init()
    init._check_port_settings('/dev/ttyACM7')
    assert init.logged['modemmanager'] == value
    assert ('99-bitsi-modemmanager.rules' in caplog.text) == \
        (value == 'may use the box')


@pytest.mark.parametrize('has_console', [True, False])
def test_python_on_windows(monkeypatch, tmp_path, has_console):
    """OpenSesame runs in pythonw.exe: python.exe next to it is used."""
    started = []
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'pythonw.exe'))
    monkeypatch.setattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000,
                        raising=False)
    monkeypatch.setattr(subprocess, 'HIGH_PRIORITY_CLASS', 0x80,
                        raising=False)
    monkeypatch.setattr(subprocess, 'Popen',
                        lambda args, **kwargs: started.append((args, kwargs)))
    if has_console:
        (tmp_path / 'python.exe').write_text('')
    bitsi = types.SimpleNamespace(_stderr=None)
    bitsi_io.Bitsi._start_process(bitsi, {'device': 'COM3'})
    (args, kwargs), = started
    assert args[0] == str(tmp_path / (
        'python.exe' if has_console else 'pythonw.exe'))
    assert args[1].endswith('bitsi_child.py')
    assert kwargs['creationflags'] == 0x08000080
