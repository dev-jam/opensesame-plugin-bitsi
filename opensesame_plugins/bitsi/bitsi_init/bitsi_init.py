# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

import sys
import time

from libopensesame.exceptions import OSException
from libopensesame.oslogging import oslogger
from ..bitsi_clock import make_clock
from ..bitsi_io import Bitsi
from ..bitsi_item import BitsiItem
from ..bitsi_port import (
    BUTTONBOX_VENDOR_IDS, COM_NUMBER_MAX, FIFO_LOG_VARIABLES, FIFO_SETTINGS,
    FIFO_SETTING_NAMES, FTDI_LOG_VARIABLES, FTDI_SETTINGS, FTDI_SETTING_NAMES,
    FTDI_VENDOR_ID, LATENCY_TIMER_MAX, LATENCY_TIMER_UNREAD_LINUX,
    LATENCY_TIMER_WHY, MODEM_MANAGER_WARNING, PORT_NAME_TWICE, PORT_NOT_ACTIVE,
    PORT_SETTINGS_2015, PORT_SETTINGS_2018, PORT_SETTINGS_FIX_2015,
    PORT_SETTINGS_FIX_2018, PORT_SETTINGS_FIX_COM, PORT_SETTINGS_MESSAGE,
    PORT_SETTINGS_MESSAGE_LINUX, PORT_SETTINGS_UNREAD, TEENSY_VENDOR_ID,
    WRONG_PORT_SETTINGS_WARNING, com_number, device_manager_name,
    devices_with_name, ignored_by_modem_manager, is_inactive_port,
    modem_manager_running, port_exists, port_settings_lines,
    probed_by_modem_manager, read_driver, read_fifo_settings_windows,
    read_ftdi_settings_windows, read_latency_timer, usb_port_info, usb_ports)

# Log variables bitsi_<name>, set by init: NA in dummy mode and for
# settings that the box or the system doesn't have, unknown when they can't
# be read
LOG_VARIABLES = (
    'type', 'port', 'driver', 'id_string', 'port_settings',
    # BITSI 2015 (latency timer also on Linux)
    'latency_timer', 'receive_bytes', 'transmit_bytes', 'min_read_timeout',
    'min_write_timeout',
    # BITSI 2018: Windows, Linux
    'use_fifo_buffers', 'receive_buffer', 'transmit_buffer', 'modemmanager')

# The mode is set on the box: hold two buttons while connecting it
MODE_BUTTONS = ('BITSI 2015 (Duemilanove): A+H simple, B+H extended; '
                'BITSI 2018 (Teensy): A+E simple, B+E extended')

# (s) after opening the port in which a box that starts sends its ID string.
# A Teensy took 0.43-0.85 s (measured); a Duemilanove first runs its
# bootloader, then shows its mode with the LEDs and two tones (0.8 s)
ID_TIMEOUT_TEENSY = 1.5
ID_TIMEOUT = 5

# (s) a BITSI 2018 restarts 0.6 s after its port was closed, e.g. by the
# previous run, and is then gone for 0.4 s (measured on Linux)
GONE_TIMEOUT = 2
GONE_INTERVAL = 0.05

DEBOUNCE_TIME_MAX = 100


class BitsiInit(BitsiItem):

    def reset(self):
        self.var.dummy_mode = 'no'
        self.var.verbose = 'yes'
        self.var.id = 'autodetect'
        self.var.port = 'autodetect'
        self.var.extended_mode = 'yes'
        self.var.debounce_time = 10
        self.var.wrong_port_settings = 'error'

    def prepare(self):
        super().prepare()
        if hasattr(self.experiment, 'bitsi_dummy_mode'):
            raise OSException('You should have only one instance of '
                              '`bitsi_init` in your experiment')
        self._init_var()
        self.experiment.cleanup_functions.append(self.close)
        if self.dummy_mode:
            self._show_message('Dummy mode enabled, prepare phase')
            return
        self._open()

    def run(self):
        self.set_item_onset()

    def close(self):
        """Ends the I/O process, which closes the port."""
        if self.experiment.bitsi_background is not None:
            oslogger.warning(
                f"'{self.experiment.bitsi_background.name}' was still "
                f"collecting buttons at the end of the experiment: no "
                f"bitsi_collect_buttons_end item ended it, so its responses "
                f"are not in the log file")
            self.experiment.bitsi_background = None
        if self.experiment.bitsi is not None:
            self.experiment.bitsi.close()
            self._show_message('BITSI closed')

    def _open(self):
        port = self._wait_for_port()
        self._check_port_name(port)
        # Before the box is opened: the settings are those of the computer
        self._check_port_settings(port)
        info = usb_port_info()(port)
        teensy = info is not None and info.vid == TEENSY_VENDOR_ID
        try:
            self.experiment.bitsi = Bitsi(
                make_clock(self.experiment), port,
                serial_number=None if info is None else info.serial_number,
                id_timeout=ID_TIMEOUT_TEENSY if teensy else ID_TIMEOUT,
                debounce_time=self.debounce_time)
        except OSException as e:
            if is_inactive_port(port):
                raise OSException(PORT_NOT_ACTIVE.format(port=port)) from e
            raise
        id_string = self.experiment.bitsi.id_string
        self.experiment.bitsi_id_string = id_string
        self._log('id_string', id_string)
        self._check_mode(id_string)

    def _wait_for_port(self):
        """Returns the port of the box, which can be restarting now."""
        end = time.monotonic() + GONE_TIMEOUT
        while True:
            last = time.monotonic() > end
            if self.port is not None:
                # Still gone after this: the I/O process says so
                if last or port_exists(self.port):
                    return self.port
            else:
                try:
                    return self._find_port(usb_ports())
                except OSException:
                    if last:
                        raise
            time.sleep(GONE_INTERVAL)

    def _check_port_name(self, port):
        """Two devices with one COM number: another box could be opened."""
        devices = devices_with_name(port)
        if len(devices) > 1:
            raise OSException(PORT_NAME_TWICE.format(
                port=port, devices='\n'.join(
                    f'    {info.description}, {info.hwid}'
                    for info in devices)))

    def _check_mode(self, id_string):
        """Checks that the box is in the mode of the init item, with the ID
        string that the box sends when it starts. A box in the wrong mode
        sends wrong triggers without an error.
        """
        mode = 'extended' if self.extended_mode else 'simple'
        if id_string is None:
            oslogger.warning(
                f'The BITSI did not send its ID string, so init could not '
                f'check that the box is in {mode} mode')
            return
        self._show_message(f'BITSI: {id_string}')
        if 'BITSI_extend mode' in id_string:
            box_mode = 'extended'
        elif 'BITSI mode' in id_string or 'BITSI event mode' in id_string:
            box_mode = 'simple'
        else:
            raise OSException(
                f"The BITSI is in a mode this plugin doesn't support "
                f"('{id_string}'). Switch it to {mode} mode: hold two "
                f"buttons while connecting it ({MODE_BUTTONS})")
        if box_mode != mode:
            raise OSException(
                f"The BITSI is in {box_mode} mode, but Bitsi Extended Mode "
                f"in the init item is "
                f"'{'yes' if self.extended_mode else 'no'}' ({mode} mode). "
                f"Change the init item, or switch the box: hold two buttons "
                f"while connecting it ({MODE_BUTTONS})")

    def _check_port_settings(self, port):
        """Checks the settings of the buttonbox port: the latency timer
        (FTDI), and on Windows our lab settings (COM number, and for the
        BITSI 2018 the FIFO buffers). On Windows one error lists all
        settings of the box. On Linux, a warning when ModemManager may use
        the BITSI 2018. The box, its port and its settings are logged.
        """
        info = usb_port_info()(port)
        self._log('port', port if info is None else info.device)
        self._log('driver', None if info is None else read_driver(info))
        if info is not None and info.vid == FTDI_VENDOR_ID:
            self._log('type', 'BITSI 2015')
            self._check_latency_timer(port, info)
        elif info is not None and info.vid in BUTTONBOX_VENDOR_IDS:
            self._log('type', 'BITSI 2018')
            if sys.platform == 'win32':
                self._check_fifo_settings(port, info)
            elif sys.platform.startswith('linux'):
                # No port settings on Linux (cdc_acm)
                self._log('port_settings', 'correct')
                self._check_modem_manager(port, info)
            else:
                self._log('port_settings', None)
        else:
            self._log('type', None)
            self._check_com_number(port)

    def _log(self, name, value):
        """Sets the log variable bitsi_<name>; None is unknown."""
        self.experiment.var.set(f'bitsi_{name}',
                                'unknown' if value is None else value)

    def _port_settings_status(self, settings):
        """Logs whether the settings (name, value, correct) are correct, and
        returns True when one of them is incorrect.
        """
        corrects = [correct for _, _, correct in settings]
        if False in corrects:
            status = 'incorrect'
        elif None in corrects:
            status = None
        else:
            status = 'correct'
        self._log('port_settings', status)
        return status == 'incorrect'

    def _wrong_port_settings(self, message):
        """An error, or a warning when the init item says so."""
        if self.wrong_port_settings == 'warning':
            oslogger.warning(message + WRONG_PORT_SETTINGS_WARNING)
            return
        raise OSException(message)

    def _check_modem_manager(self, port, info):
        """The BITSI 2018 (Teensy) says it takes modem commands: a running
        ModemManager opens its port when it is connected, unless udev rules
        make it ignore the box.
        """
        if not modem_manager_running():
            self._log('modemmanager', 'not running')
            return
        if not probed_by_modem_manager(port) \
                or ignored_by_modem_manager(port):
            self._log('modemmanager', 'does not use the box')
            return
        self._log('modemmanager', 'may use the box')
        oslogger.warning(MODEM_MANAGER_WARNING.format(port=info.device,
                                                      vid=info.vid))

    def _port_row(self, info):
        number = com_number(info.device)
        return 'Port', info.device, number is None or \
            number <= COM_NUMBER_MAX

    def _check_latency_timer(self, port, info):
        """The FTDI chip of the BITSI 2015 (Duemilanove) box sends
        small amounts of data after its latency timer: 16 ms by default, so
        button presses can arrive up to 16 ms late. It should be 1 ms; on
        Windows it can change back.
        """
        if sys.platform == 'win32':
            self._check_ftdi_settings(port, info)
            return
        latency, where = read_latency_timer(info)
        self._log('latency_timer', latency)
        if latency is None:
            self._log('port_settings', None)
            if sys.platform.startswith('linux'):
                oslogger.warning(LATENCY_TIMER_UNREAD_LINUX.format(
                    port=info.device, sysfs=where))
            else:
                oslogger.warning(
                    f'Could not read the latency timer of the FTDI port {port} '
                    f'({where}): it should be {LATENCY_TIMER_MAX} ms, otherwise '
                    f'button presses can arrive up to 16 ms late')
            return
        self._show_message(f'Latency timer of {port}: {latency} ms')
        # Only Linux has a value here (sysfs)
        settings = [('Latency Timer (msec)', latency,
                     latency <= LATENCY_TIMER_MAX)]
        if self._port_settings_status(settings):
            self._wrong_port_settings(PORT_SETTINGS_MESSAGE_LINUX.format(
                port=info.device, sysfs=where,
                current=port_settings_lines(settings)))

    def _check_ftdi_settings(self, port, info):
        """The BITSI 2015 (FTDI) box on Windows: the latency timer (see
        above) and our lab settings for its port, a COM number below 10, USB
        transfer sizes of 64 bytes and minimum read and write timeouts of 0.
        """
        ftdi = read_ftdi_settings_windows(info)
        device = device_manager_name(info, 'USB Serial Port')
        if ftdi is None:
            oslogger.warning(PORT_SETTINGS_UNREAD.format(
                port=info.device, why=LATENCY_TIMER_WHY,
                expected=PORT_SETTINGS_2015, device=device))
        else:
            self._show_message(f'FTDI settings of {port}: {ftdi}')
        settings = [self._port_row(info)]
        for setting, required in FTDI_SETTINGS.items():
            value = None if ftdi is None else ftdi[setting]
            self._log(FTDI_LOG_VARIABLES[setting], value)
            if value is None:
                settings.append((FTDI_SETTING_NAMES[setting],
                                 'could not be read', None))
                continue
            if setting == 'LatencyTimer':
                correct = isinstance(value, int) and 1 <= value <= required
            else:
                correct = value == required
            settings.append((FTDI_SETTING_NAMES[setting], value, correct))
        if self._port_settings_status(settings):
            self._wrong_port_settings(PORT_SETTINGS_MESSAGE.format(
                port=info.device, current=port_settings_lines(settings),
                device=device, fix=PORT_SETTINGS_FIX_2015))

    def _check_fifo_settings(self, port, info):
        """The BITSI 2018 (Teensy) box is a USB serial port (usbser.sys) on
        Windows; our lab settings for its port are a COM number below 10,
        Use FIFO buffers off and the receive and transmit buffers Low (1).
        """
        fifo = read_fifo_settings_windows(info)
        device = device_manager_name(info, 'USB Serial Device')
        if fifo is None:
            oslogger.warning(PORT_SETTINGS_UNREAD.format(
                port=info.device, why='', expected=PORT_SETTINGS_2018,
                device=device))
        else:
            self._show_message(f'FIFO settings of {port}: {fifo}')
        settings = [self._port_row(info)]
        for setting in FIFO_SETTINGS:
            if fifo is None:
                self._log(FIFO_LOG_VARIABLES[setting], None)
                settings.append((FIFO_SETTING_NAMES[setting],
                                 'could not be read', None))
                continue
            value = fifo[setting]
            if setting == 'ForceFifoEnable':
                shown = {0: 'off', 1: 'on'}.get(value, value)
            else:
                shown = 'Low (1)' if value == 1 else value
            self._log(FIFO_LOG_VARIABLES[setting],
                      shown if setting == 'ForceFifoEnable' else value)
            settings.append((FIFO_SETTING_NAMES[setting], shown,
                             value == FIFO_SETTINGS[setting]))
        if self._port_settings_status(settings):
            self._wrong_port_settings(PORT_SETTINGS_MESSAGE.format(
                port=info.device, current=port_settings_lines(settings),
                device=device, fix=PORT_SETTINGS_FIX_2018))

    def _check_com_number(self, port):
        """Our lab setting for the port on Windows, also when it isn't
        known which box it is: a COM number below 10. The other settings of
        such a port are unknown.
        """
        self._log('port_settings', None)
        if sys.platform != 'win32':
            return
        number = com_number(port)
        if number is None or number <= COM_NUMBER_MAX:
            return
        self._log('port_settings', 'incorrect')
        name = f'COM{number}'
        self._wrong_port_settings(PORT_SETTINGS_MESSAGE.format(
            port=name, current=port_settings_lines([('Port', name, False)]),
            device=f'the device on {name}', fix=PORT_SETTINGS_FIX_COM))

    def _find_port(self, ports):
        """Chooses a port from the USB serial ports (pyserial's information,
        the one connected last first). Other USB serial devices, e.g. an
        audio interface, are recognised by their USB vendor id. Autodetect
        takes the first buttonbox; a device id takes that position.
        """
        def describe(ports):
            return ', '.join(f'{info.device} ({info.description}, '
                             f'{info.hwid})' for info in ports) or 'none'

        boxes = [info for info in ports if info.vid in BUTTONBOX_VENDOR_IDS]
        if not ports:
            raise OSException('Could not find the BITSI: no USB serial device '
                              'found')
        if self.id is None:
            if boxes:
                return boxes[0].device
            raise OSException(f'Could not find the BITSI. Other USB serial '
                              f'devices: {describe(ports)}')
        if self.id >= len(ports):
            raise OSException(
                f'Could not find the BITSI: no USB serial device with device '
                f'id {self.id} (0 is the device connected last). USB serial '
                f'devices: {describe(ports)}')
        info = ports[self.id]
        if info not in boxes:
            raise OSException(
                f'Could not find the BITSI: device id {self.id} is another '
                f'USB device: {describe([info])}. Buttonboxes: '
                f'{describe(boxes)}')
        return info.device

    def _init_var(self):
        dummy_mode = self._prepare_checkbox('dummy_mode', 'Dummy Mode')
        verbose = self._prepare_checkbox('verbose', 'Verbose Mode')
        self.extended_mode = self._prepare_checkbox('extended_mode',
                                                    'Bitsi Extended Mode')
        self.wrong_port_settings = self.var.wrong_port_settings
        if self.wrong_port_settings not in ('error', 'warning'):
            raise OSException(f"Wrong port settings should be 'error' or "
                              f"'warning', not '{self.wrong_port_settings}'")
        self.debounce_time = self.var.debounce_time
        if not isinstance(self.debounce_time, (int, float)) or \
                not 0 <= self.debounce_time <= DEBOUNCE_TIME_MAX:
            raise OSException(f"Debounce time should be a number from 0 (off) "
                              f"to {DEBOUNCE_TIME_MAX} ms, not "
                              f"'{self.debounce_time}'")
        # None: the first buttonbox found
        device_id = self.var.id
        self.id = None if device_id == 'autodetect' else device_id
        port = str(self.var.port)
        self.port = None if port == 'autodetect' else port
        if self.port == '':
            raise OSException("Port should be the name of a port, e.g. COM3, "
                              "or 'autodetect'")
        # The device id is only used to choose a port
        if self.port is None and self.id is not None and (
                not isinstance(self.id, int) or self.id < 0):
            raise OSException(
                f"Device id should be a number (0 is the device connected "
                f"last) or 'autodetect', not '{device_id}'. Use Port for a "
                f"port name")

        # Shared with the other items
        self.experiment.bitsi_dummy_mode = dummy_mode
        self.experiment.bitsi_verbose = verbose
        self.experiment.bitsi_extended_mode = self.extended_mode
        self.experiment.bitsi_id_string = None
        # The open box, and the item that collects in the background at the
        # moment
        self.experiment.bitsi = None
        self.experiment.bitsi_background = None
        self._check_init()
        # Log variables: NA until the box is checked (and in dummy mode)
        for name in LOG_VARIABLES:
            self.experiment.var.set(f'bitsi_{name}', 'NA')
