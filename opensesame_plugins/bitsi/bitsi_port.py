# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

# The ports of the buttonboxes: finding them, and reading the settings of a
# port that make the timing of a box wrong. From opensesame-plugin-radboudbox
# (7.1.4), where they were tested on Windows and Linux.

import os
import re
import sys

# USB vendor ids of the boards in the buttonboxes: FTDI (USB UART of the
# Arduino Duemilanove, BITSI 2015), Arduino and Teensy (BITSI 2018)
BUTTONBOX_VENDOR_IDS = {0x0403, 0x2341, 0x2A03, 0x16C0}

FTDI_VENDOR_ID = 0x0403
TEENSY_VENDOR_ID = 0x16C0
# The FTDI chip sends small amounts of data after its latency timer (ms)
LATENCY_TIMER_MAX = 1
SYSFS_USB_SERIAL = '/sys/bus/usb-serial/devices'

# The FTDI driver keeps the Advanced port settings of a COM port (BITSI
# 2015) in the Device Parameters of its FTDIBUS key. ConfigData holds the
# USB transfer sizes: byte 2 transmit, byte 3 receive, as (size / 64) - 1
# (my registry exports: 0 is 64, 0x1f 2048 and 0x3f 4096 bytes)
REGISTRY_FTDIBUS = r'SYSTEM\CurrentControlSet\Enum\FTDIBUS'
FTDI_SETTINGS = {'RxTransferSize': 64, 'TxTransferSize': 64,
                 'LatencyTimer': LATENCY_TIMER_MAX, 'MinReadTimeout': 0,
                 'MinWriteTimeout': 0}
FTDI_SETTING_NAMES = {'RxTransferSize': 'Receive (Bytes)',
                      'TxTransferSize': 'Transmit (Bytes)',
                      'LatencyTimer': 'Latency Timer (msec)',
                      'MinReadTimeout': 'Minimum Read Timeout (msec)',
                      'MinWriteTimeout': 'Minimum Write Timeout (msec)'}
# A setting that isn't in the registry: the driver's default
FTDI_SETTING_DEFAULTS = {'RxTransferSize': 4096, 'TxTransferSize': 4096,
                         'LatencyTimer': 16, 'MinReadTimeout': 0,
                         'MinWriteTimeout': 0}

# Windows keeps the Advanced port settings of a USB serial port (usbser.sys,
# BITSI 2018) in its Device Parameters. Required: Use FIFO buffers off,
# receive and transmit buffer Low (1)
REGISTRY_USB = r'SYSTEM\CurrentControlSet\Enum\USB'
FIFO_SETTINGS = {'ForceFifoEnable': 0, 'RxFIFO': 1, 'TxFIFO': 1}
FIFO_SETTING_NAMES = {'ForceFifoEnable': 'Use FIFO buffers',
                      'RxFIFO': 'Receive Buffer',
                      'TxFIFO': 'Transmit Buffer'}
# A setting that was never changed in the Device Manager isn't in the
# registry: its default (Use FIFO buffers on, buffers High)
FIFO_SETTING_DEFAULTS = {'ForceFifoEnable': 1, 'RxFIFO': 14, 'TxFIFO': 16}

# The connected devices of a driver
REGISTRY_SERVICE_ENUM = r'SYSTEM\CurrentControlSet\Services\{}\Enum'

# The ports that the drivers made
REGISTRY_SERIALCOMM = r'HARDWARE\DEVICEMAP\SERIALCOMM'

# Our lab setting for the buttonbox port on Windows: COM1-COM9
COM_NUMBER_MAX = 9

# The error that lists the port settings of a box on Windows. OpenSesame
# shows it as Markdown (and as text in the console): blank lines between
# paragraphs, indented lines keep their line breaks
PORT_SETTINGS_CURRENT = (
    'The port settings of the BITSI on {port} are wrong:\n\n'
    'Current settings are:\n\n'
    '{current}\n\n')
PORT_SETTINGS_MESSAGE = PORT_SETTINGS_CURRENT + (
    'Please go to:\n\n'
    '    Device Manager > Ports (COM & LPT) > {device} > Port Settings > '
    'Advanced\n\n'
    '{fix}')
# The lab settings of the ports, as the Device Manager shows them
PORT_SETTINGS_COM = '    Port: COM3 (or another COM port below 10)'
PORT_SETTINGS_2018 = (
    PORT_SETTINGS_COM + '\n'
    '    Use FIFO buffers: off\n'
    '    Receive Buffer: Low (1)\n'
    '    Transmit Buffer: Low (1)')
PORT_SETTINGS_2015 = (
    PORT_SETTINGS_COM + '\n'
    '    Receive (Bytes): 64\n'
    '    Transmit (Bytes): 64\n'
    '    Latency Timer (msec): 1\n'
    '    Minimum Read Timeout (msec): 0\n'
    '    Minimum Write Timeout (msec): 0')
PORT_SETTINGS_FIX_2018 = (
    'Set the following when incorrect, the order is important!\n\n'
    '1. First set "COM Port Number" to a COM port below 10.\n'
    '2. Then set both "Receive Buffer" and "Transmit Buffer" to "Low (1)", '
    'by moving the sliders all the way to the left.\n'
    '3. Finally, uncheck "Use FIFO buffers".\n\n'
    'Now you should see:\n\n' + PORT_SETTINGS_2018)
PORT_SETTINGS_FIX_2015 = (
    'Set the following when incorrect:\n\n' + PORT_SETTINGS_2015 + '\n\n'
    'Leave the other settings as they are.')
# A port of an unknown box: only the COM number is known
PORT_SETTINGS_FIX_COM = (
    'Set "COM Port Number" to a free COM port below 10.\n\n'
    'Now you should see:\n\n' + PORT_SETTINGS_COM)
# The warning when the port settings can't be read from the registry
PORT_SETTINGS_UNREAD = (
    'Could not read the port settings of the BITSI on {port}: '
    'its registry key was not found or could not be read, or several keys '
    'have this port name and the connected box could not be told '
    'apart.{why}\n\n'
    'They should be:\n\n'
    '{expected}\n\n'
    'Please check them in:\n\n'
    '    Device Manager > Ports (COM & LPT) > {device} > Port Settings > '
    'Advanced')
LATENCY_TIMER_WHY = (' With a latency timer above 1 ms, button presses can '
                     'arrive up to 16 ms late.')

# Linux: the latency timer of the BITSI 2015 is in sysfs, written by the
# ftdi_sio driver; the chip starts at 16 ms when it is connected
PORT_SETTINGS_FIX_LINUX = (
    'Please run:\n\n'
    '    echo 1 | sudo tee {sysfs}\n\n'
    'This lasts until the box is disconnected. To set it permanently, add '
    'a udev rule, then disconnect and reconnect the box:\n\n'
    '    echo \'ACTION=="add", SUBSYSTEM=="usb-serial", DRIVER=="ftdi_sio", '
    'ATTR{{latency_timer}}="1"\' | sudo tee '
    '/etc/udev/rules.d/99-ftdi-latency-timer.rules\n'
    '    sudo udevadm control --reload-rules\n\n'
    'Now you should see:\n\n'
    '    cat {sysfs}\n'
    '    1')
PORT_SETTINGS_MESSAGE_LINUX = PORT_SETTINGS_CURRENT + PORT_SETTINGS_FIX_LINUX
# The warning when the latency timer can't be read from sysfs
LATENCY_TIMER_UNREAD_LINUX = (
    'Could not read the latency timer of the BITSI on {port} '
    '({sysfs}).' + LATENCY_TIMER_WHY + '\n\n'
    'It should be:\n\n'
    '    Latency Timer (msec): 1\n\n' + PORT_SETTINGS_FIX_LINUX)

# Linux: ModemManager probes a new cdc_acm port whose interface says it
# takes modem (AT) commands (protocol 1-6), as the Teensy (BITSI 2018) does:
# it opens the port and sends commands to the box. It ignores a device with
# ID_MM_DEVICE_IGNORE=1 on the USB device or on the port (its mm-filter.c),
# set by udev rules; udev keeps the properties of each device in its
# database, /run/udev/data/c<major>:<minor>
PROC = '/proc'
SYSFS_TTY = '/sys/class/tty'
UDEV_DATA = '/run/udev/data'
MODEM_MANAGER_WARNING = (
    'ModemManager is running and may use the BITSI on {port}: '
    'when the box is connected, ModemManager can open its port and send '
    'modem commands to it. To make ModemManager ignore the box, run:\n\n'
    '    echo \'ATTRS{{idVendor}}=="{vid:04x}", '
    'ENV{{ID_MM_DEVICE_IGNORE}}="1", '
    'ENV{{ID_MM_PORT_IGNORE}}="1"\' | sudo tee '
    '/etc/udev/rules.d/99-bitsi-modemmanager.rules\n'
    '    sudo udevadm control --reload-rules\n\n'
    'then disconnect and reconnect the box. For a Teensy, the udev rules '
    'of PJRC (https://www.pjrc.com/teensy/00-teensy.rules) do the same. Or '
    'remove ModemManager when you don\'t use a modem.')

# Windows: the name of a port in the registry, that the Device Manager and
# pyserial show, isn't always a port that exists
PORT_NAME_TWICE = (
    'More than one device has the port name {port}:\n\n'
    '{devices}\n\n'
    'Windows can open only one of them. Give each its own COM port below 10 '
    'in:\n\n'
    '    Device Manager > Ports (COM & LPT) > (the device) > Port Settings > '
    'Advanced\n\n'
    'Then restart the computer.')
PORT_NOT_ACTIVE = (
    'Windows shows the BITSI as {port}, but there is no port with that name. '
    'This happens after its COM port number was changed, or when another '
    'device had the same number.\n\n'
    'Disconnect the box and connect it again. When that does not help, '
    'restart the computer.')

FTDI_LOG_VARIABLES = {'LatencyTimer': 'latency_timer',
                      'RxTransferSize': 'receive_bytes',
                      'TxTransferSize': 'transmit_bytes',
                      'MinReadTimeout': 'min_read_timeout',
                      'MinWriteTimeout': 'min_write_timeout'}
FIFO_LOG_VARIABLES = {'ForceFifoEnable': 'use_fifo_buffers',
                      'RxFIFO': 'receive_buffer',
                      'TxFIFO': 'transmit_buffer'}
WRONG_PORT_SETTINGS_WARNING = (
    '\n\nWrong port settings is set to warning in the init item: the '
    'experiment continues.')


def com_number(port):
    """Returns the number of a Windows COM port (COM12 or \\\\.\\COM12),
    or None for another name.
    """
    match = re.fullmatch(r'(?:\\\\\.\\)?COM(\d+)', port, re.IGNORECASE)
    return None if match is None else int(match.group(1))


def device_manager_name(info, default):
    """The name of a port in the Device Manager, e.g. USB Serial Device
    (COM4): pyserial's description is the device's friendly name.
    """
    if info.description and info.device in info.description:
        return info.description
    return f'{default} ({info.device})'


def port_settings_lines(settings):
    """Lines of (name, value, correct) for the error; correct is None when
    the setting could not be read.
    """
    return '\n'.join(
        f'    {name}: {value}' + (
            '' if correct is None
            else f' ({"correct" if correct else "incorrect"})')
        for name, value, correct in settings)


def modem_manager_running():
    """Whether a ModemManager process runs."""
    try:
        pids = [pid for pid in os.listdir(PROC) if pid.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            with open(os.path.join(PROC, pid, 'comm')) as f:
                if f.read().strip() == 'ModemManager':
                    return True
        except OSError:
            continue
    return False


def probed_by_modem_manager(port):
    """Whether ModemManager would probe the port: the protocol of its USB
    interface says modem (AT) commands (1-6). The tty is in sysfs at
    <interface>/tty/<name>. False when that can't be read.
    """
    tty = os.path.join(SYSFS_TTY, os.path.basename(os.path.realpath(port)))
    interface = os.path.dirname(os.path.dirname(os.path.realpath(tty)))
    try:
        with open(os.path.join(interface, 'bInterfaceProtocol')) as f:
            return 1 <= int(f.read(), 16) <= 6
    except (OSError, ValueError):
        return False


def ignored_by_modem_manager(port):
    """Whether udev set ID_MM_DEVICE_IGNORE=1 on the port's tty or on the
    USB device above it (the devices in sysfs with a device number), as
    udev rules for the Teensy do.
    """
    path = os.path.realpath(os.path.join(
        SYSFS_TTY, os.path.basename(os.path.realpath(port))))
    while path not in ('/', '/sys', '/sys/devices', ''):
        try:
            with open(os.path.join(path, 'dev')) as f:
                device_id = f'c{f.read().strip()}'
            with open(os.path.join(UDEV_DATA, device_id)) as f:
                if 'E:ID_MM_DEVICE_IGNORE=1' in f.read().splitlines():
                    return True
        except OSError:
            pass
        path = os.path.dirname(path)
    return False


def usb_port_info():
    """Returns a function that gives pyserial's information on a port (also
    through a symbolic link), or None.
    """
    from serial.tools import list_ports
    usb_info = {}
    for info in list_ports.comports():
        usb_info[info.device] = info
        usb_info[os.path.realpath(info.device)] = info
    return lambda port: usb_info.get(port,
                                     usb_info.get(os.path.realpath(port)))


def port_exists(port):
    """Whether the computer has this port now. Windows has no file for it."""
    from serial.tools import list_ports
    return os.path.exists(port) or any(
        info.device.upper() == port.upper() for info in list_ports.comports())


def devices_with_name(port):
    """Returns pyserial's information on every device that has this port name:
    on Windows two boxes can have the same one.
    """
    from serial.tools import list_ports
    number = com_number(port)
    return [info for info in list_ports.comports()
            if number is not None and com_number(info.device) == number]


def is_inactive_port(port):
    """Whether Windows shows a device with this port name, while its drivers
    made no port with that name. False when that can't be read.
    """
    if sys.platform != 'win32' or not devices_with_name(port):
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            REGISTRY_SERIALCOMM) as key:
            names = [winreg.EnumValue(key, i)[1]
                     for i in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        return False
    return com_number(port) not in [com_number(str(name)) for name in names]


def usb_ports():
    """Returns pyserial's information on the USB serial ports, the one that
    was connected last first.
    """
    from serial.tools import list_ports
    ports = [info for info in list_ports.comports() if info.vid is not None]
    if sys.platform == 'win32':
        order = windows_connection_order()

        def position(info):
            for i, (vid, serial_number) in enumerate(order):
                # The FTDI driver adds a letter to the serial number
                if info.vid == vid and info.serial_number is not None and \
                        info.serial_number.upper() in (serial_number,
                                                       serial_number + 'A'):
                    return i
            return len(order)
        return sorted(ports, key=position)

    def connected(info):
        # When the device file was made (its modification time changes when
        # the port is used)
        try:
            return os.stat(info.device).st_ctime
        except OSError:
            return 0
    return sorted(ports, key=connected, reverse=True)


def windows_connection_order():
    """Returns (vendor id, serial number) of the connected USB serial devices,
    the one connected last first: Windows numbers them in the Enum key of
    their driver (USB\\VID_0403&PID_6001\\<serial number>), as rusocsci
    reads them.
    """
    import winreg
    order = []
    for service in 'FTDIBUS', 'usbser':
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                REGISTRY_SERVICE_ENUM.format(service)) as key:
                devices = [winreg.QueryValueEx(key, str(i))[0] for i in
                           range(winreg.QueryValueEx(key, 'Count')[0])]
        except OSError:
            # No device of this driver
            continue
        for device in reversed(devices):
            match = re.fullmatch(r'USB\\VID_([0-9A-F]{4})[^\\]*\\(.*)',
                                 device.upper())
            if match:
                order.append((int(match.group(1), 16), match.group(2)))
    return order


def read_latency_timer(info):
    """Returns the latency timer (ms) of an FTDI port and where it is set,
    or None for the timer when it can't be read.
    """
    if sys.platform.startswith('linux'):
        path = os.path.join(SYSFS_USB_SERIAL, os.path.basename(info.device),
                            'latency_timer')
        try:
            with open(path) as f:
                return int(f.read()), path
        except (OSError, ValueError):
            return None, path
    return None, sys.platform


def read_ftdi_settings_windows(info):
    """The FTDI driver keeps the settings of each COM port in the registry:
    FTDIBUS/VID_<vid>+PID_<pid>+<serial number>/<instance>/Device Parameters
    (PortName, LatencyTimer, MinReadTimeout, MinWriteTimeout, and the USB
    transfer sizes in ConfigData). Returns these settings (the default for
    a value that isn't there, None for transfer sizes that can't be read),
    or None when the port isn't found.
    """
    import winreg
    parameters = find_port_parameters(REGISTRY_FTDIBUS, f'VID_{info.vid:04X}+',
                                      info, is_ftdibus_device(info))
    if parameters is None:
        return None
    settings = dict(FTDI_SETTING_DEFAULTS)
    for setting in ('LatencyTimer', 'MinReadTimeout', 'MinWriteTimeout'):
        try:
            settings[setting] = winreg.QueryValueEx(parameters, setting)[0]
        except OSError:
            pass
    try:
        config = winreg.QueryValueEx(parameters, 'ConfigData')[0]
    except OSError:
        config = None
    if config is not None:
        if isinstance(config, bytes) and len(config) >= 4:
            settings['TxTransferSize'] = (config[2] + 1) * 64
            settings['RxTransferSize'] = (config[3] + 1) * 64
        else:
            settings['TxTransferSize'] = settings['RxTransferSize'] = None
    return settings


def is_usb_device(info):
    """Returns is_device() for find_port_key() under Enum\\USB: pyserial
    takes the serial number from the instance (not for a composite device,
    MI_xx, whose instance is a Windows id).
    """
    def is_device(device, instance):
        return info.pid is not None and info.serial_number is not None \
            and device.upper() == f'VID_{info.vid:04X}&PID_{info.pid:04X}' \
            and instance.upper() == info.serial_number.upper()
    return is_device


def is_ftdibus_device(info):
    """Returns is_device() for find_port_key() under Enum\\FTDIBUS: the
    serial number is in the device name.
    """
    def is_device(device, instance):
        return info.pid is not None and info.serial_number is not None \
            and device.upper() == (f'VID_{info.vid:04X}+PID_{info.pid:04X}+'
                                   f'{info.serial_number}').upper()
    return is_device


def find_port_key(path, prefix, info, is_device):
    """Returns the registry key of a port: the instance under path (HKLM,
    <device>/<instance>, device names that start with prefix) whose
    Device Parameters have the port as PortName. Windows keeps the keys of
    devices that were connected before, and several can have the same
    PortName (two BITSI 2018 boxes both had COM4): then
    is_device(device, instance) chooses the connected one. Returns None
    when the port isn't found or can't be told apart.
    """
    import winreg
    # A key that can't be read is skipped, as a port without the values
    try:
        bus = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
        devices = [winreg.EnumKey(bus, i)
                   for i in range(winreg.QueryInfoKey(bus)[0])]
    except OSError:
        return None
    found = []
    for name in devices:
        if not name.upper().startswith(prefix):
            continue
        try:
            device = winreg.OpenKey(bus, name)
            instances = [winreg.EnumKey(device, j)
                         for j in range(winreg.QueryInfoKey(device)[0])]
        except OSError:
            continue
        for instance in instances:
            try:
                parameters = winreg.OpenKey(
                    device, instance + r'\Device Parameters')
                port_name = winreg.QueryValueEx(parameters, 'PortName')[0]
            except OSError:
                continue
            if port_name.upper() == info.device.upper():
                found.append((name, instance, device))
    if len(found) > 1:
        found = [key for key in found if is_device(key[0], key[1])]
    if len(found) != 1:
        return None
    try:
        return winreg.OpenKey(found[0][2], found[0][1])
    except OSError:
        return None


def find_port_parameters(path, prefix, info, is_device):
    """Returns the Device Parameters key of a port (see find_port_key()),
    or None.
    """
    import winreg
    key = find_port_key(path, prefix, info, is_device)
    if key is None:
        return None
    try:
        return winreg.OpenKey(key, 'Device Parameters')
    except OSError:
        return None


def read_driver(info):
    """Returns the name of the port's driver (e.g. ftdi_sio or cdc_acm on
    Linux, FTSER2K or usbser on Windows), or None.
    """
    if sys.platform.startswith('linux'):
        driver = os.path.join(SYSFS_TTY,
                              os.path.basename(os.path.realpath(info.device)),
                              'device', 'driver')
        if not os.path.exists(driver):
            return None
        return os.path.basename(os.path.realpath(driver))
    if sys.platform != 'win32':
        return None
    import winreg
    if info.vid == FTDI_VENDOR_ID:
        key = find_port_key(REGISTRY_FTDIBUS, f'VID_{info.vid:04X}+', info,
                            is_ftdibus_device(info))
    else:
        key = find_port_key(REGISTRY_USB, f'VID_{info.vid:04X}&', info,
                            is_usb_device(info))
    if key is None:
        return None
    try:
        return str(winreg.QueryValueEx(key, 'Service')[0])
    except OSError:
        return None


def read_fifo_settings_windows(info):
    """Windows keeps the settings of a USB serial port in the registry:
    USB/VID_<vid>&PID_<pid>/<serial number>/Device Parameters (PortName, and
    the Advanced port settings ForceFifoEnable, RxFIFO and TxFIFO once they
    were changed in the Device Manager). Returns these settings (the default
    for a value that isn't set), or None when the port isn't found.
    """
    import winreg
    parameters = find_port_parameters(REGISTRY_USB, f'VID_{info.vid:04X}&',
                                      info, is_usb_device(info))
    if parameters is None:
        return None
    settings = {}
    for setting in FIFO_SETTINGS:
        try:
            settings[setting] = winreg.QueryValueEx(parameters, setting)[0]
        except OSError:
            # Never changed: the default (on, High)
            settings[setting] = FIFO_SETTING_DEFAULTS[setting]
    return settings
