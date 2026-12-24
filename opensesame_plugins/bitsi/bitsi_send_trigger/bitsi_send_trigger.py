# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.exceptions import OSException
from libqtopensesame.items.qtautoplugin import QtAutoPlugin
from ..bitsi_item import BitsiItem


class BitsiSendTrigger(BitsiItem):

    def reset(self):
        self.var.value = 0
        self.var.pulse_mode = 'no'
        self.var.pulse_time = 50

    def prepare(self):
        super().prepare()
        self._check_init()
        self.pulse_mode = self._prepare_checkbox('pulse_mode',
                                                 'Enable Pulse Mode')

    def run(self):
        # The value and pulse time may be set by an earlier item
        value = self.var.value
        if not isinstance(value, int) or not 0 <= value <= 255:
            raise OSException(f"Trigger value should be a whole number from 0 "
                              f"to 255, not '{value}'")
        if self.pulse_mode:
            pulse_time = self.var.pulse_time
            if not isinstance(pulse_time, int) or pulse_time < 0:
                raise OSException(f"Pulse time should be a whole number of 0 "
                                  f"ms or more, not '{pulse_time}'")
        # Nothing between setting and resetting the trigger, so the message
        # comes last. Dummy mode waits as well, so the timing is the same
        self._send(value)
        if self.pulse_mode:
            self.clock.sleep(pulse_time)
            self._send(0, onset=False)
        pulse = f', pulse of {pulse_time} ms' if self.pulse_mode else ''
        sent = 'Dummy mode, NOT sent:' if self.dummy_mode else 'Sent'
        self._show_message(f'{sent} trigger value {value}{pulse}')

    def _send(self, value, onset=True):
        """Sends a value; the onset of the item is when it was sent."""
        t = None
        if not self.dummy_mode:
            data = bytes([value])
            if self.experiment.bitsi_extended_mode:
                data = b'M' + data
            t = self.experiment.bitsi.write(data)
        if onset:
            self.set_item_onset(t)


class QtBitsiSendTrigger(BitsiSendTrigger, QtAutoPlugin):

    def __init__(self, name, experiment, script=None):
        BitsiSendTrigger.__init__(self, name, experiment, script)
        QtAutoPlugin.__init__(self, __file__)

    def init_edit_widget(self):
        super().init_edit_widget()
        self.checkbox_pulse_mode.stateChanged.connect(
            self._update_pulse_time)

    def edit_widget(self):
        # auto_edit_widget() enables all controls again
        widget = super().edit_widget()
        self._update_pulse_time()
        return widget

    def _update_pulse_time(self):
        self.line_edit_pulse_time.setEnabled(
            self.checkbox_pulse_mode.isChecked())
