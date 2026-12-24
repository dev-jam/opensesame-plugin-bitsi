# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.exceptions import OSException
from libqtopensesame.items.qtautoplugin import QtAutoPlugin
from ..bitsi_item import BitsiItem

# What the box receives for each command; VALUE_COMMANDS: then the value
COMMANDS = {
    'Calibrate Sound': b'CS',
    'Calibrate Voice': b'CV',
    'Detect Sound': b'DS',
    'Detect Voice': b'DV',
    'Marker Out': b'M',
    'Pulse Out': b'P',
    'Pulse Time': b'X',
    'Analog Out 1': b'Y',
    'Analog Out 2': b'Z',
    'Tone': b'T',
    'Analog In 1': b'A1',
    'Analog In 2': b'A2',
    'Analog In 3': b'A3',
    'Analog In 4': b'A4',
    'LEDs Off': b'LX',
    'LEDs Input': b'LI',
    'LEDs Output': b'LO'}

# Tone is one character: a value after it would be read as a new command
VALUE_COMMANDS = ('Marker Out', 'Pulse Out', 'Pulse Time', 'Analog Out 1',
                  'Analog Out 2')

# The item waits after these: be silent
CALIBRATE_COMMANDS = 'Calibrate Sound', 'Calibrate Voice'
CALIBRATE_TIME = 1000

# Not in the oldest firmware (2014), whose ID string ends with "Ready!";
# newer firmware adds a version after it (" 2015-11-18", " w:2018")
NEWER_FIRMWARE_COMMANDS = 'Pulse Out', 'Pulse Time'


class BitsiSendControl(BitsiItem):

    def reset(self):
        self.var.command = 'Calibrate Sound'
        self.var.command_value = 0

    def prepare(self):
        super().prepare()
        self._check_init()
        if not self.experiment.bitsi_extended_mode:
            raise OSException('`bitsi_send_control` only works in Bitsi '
                              'extended mode (an option of the init item)')
        self.command = self.var.command
        if self.command not in COMMANDS:
            raise OSException(f"Unknown command '{self.command}', choose one "
                              f"of: {', '.join(COMMANDS)}")
        # The 2014 firmware ignores the command, and may read its value as
        # the start of a new command
        id_string = self.experiment.bitsi_id_string
        if self.command in NEWER_FIRMWARE_COMMANDS and \
                id_string is not None and id_string.endswith('Ready!'):
            raise OSException(
                f"'{self.command}' needs newer buttonbox firmware (2015-11-18 "
                f"or 2018); this box has the 2014 firmware ('{id_string}'). "
                f"For a pulse, use `bitsi_send_trigger` with pulse mode")

    def run(self):
        data = COMMANDS[self.command]
        message = self.command
        if self.command in VALUE_COMMANDS:
            # The value may be set by an earlier item
            value = self.var.command_value
            if not isinstance(value, int) or not 0 <= value <= 255:
                raise OSException(f"Command value should be a whole number "
                                  f"from 0 to 255, not '{value}'")
            data += bytes([value])
            message = f'{self.command} {value}'
        if self.command.startswith('Analog In'):
            self._run_analog_in()
            return
        if self.dummy_mode:
            self.set_item_onset()
            self._show_message(f'Dummy mode, NOT sent: {message}')
        else:
            self.set_item_onset(self.experiment.bitsi.write(data))
            self._show_message(f'Sent {message}')
        # Dummy mode waits as well, so the timing is the same
        if self.command in CALIBRATE_COMMANDS:
            self.clock.sleep(CALIBRATE_TIME)

    def _run_analog_in(self):
        self.set_item_onset()
        value = 'NA'
        if not self.dummy_mode:
            value = self.experiment.bitsi.analog_in(int(self.command[-1]))
            if value is None:
                raise OSException(f"The BITSI did not answer "
                                  f"'{self.command}'")
        self.experiment.var.set(f'analog_in_{self.name}', value)
        self._show_message(f'{self.command}: {value}')

    def var_info(self):
        info = super().var_info()
        if str(self.var.get('command', _eval=False)).startswith('Analog In'):
            info.append((f'analog_in_{self.name}', '[Value of the box]'))
        return info


class QtBitsiSendControl(BitsiSendControl, QtAutoPlugin):

    def __init__(self, name, experiment, script=None):
        BitsiSendControl.__init__(self, name, experiment, script)
        QtAutoPlugin.__init__(self, __file__)

    def apply_edit_changes(self):
        if not super().apply_edit_changes():
            return False
        self._update_command_value()
        return True

    def edit_widget(self):
        widget = super().edit_widget()
        self._update_command_value()
        return widget

    def _update_command_value(self):
        """Enables the value field only for commands that take a value."""
        self.line_edit_command_value.setEnabled(
            self.var.command in VALUE_COMMANDS)
