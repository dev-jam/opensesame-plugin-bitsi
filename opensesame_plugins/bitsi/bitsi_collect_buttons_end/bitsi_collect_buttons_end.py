# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.exceptions import OSException
from ..bitsi_item import BitsiItem
from ..qt_mode_icon import QtModeIcon


class BitsiCollectButtonsEnd(BitsiItem):
    """Ends the background collection of a bitsi_collect_buttons item, and
    logs its responses.
    """

    def reset(self):
        self.var.action = 'wait'

    def prepare(self):
        super().prepare()
        self._check_init()
        self.action = self.var.action
        if self.action not in ('wait', 'stop'):
            raise OSException(f"Action should be 'wait' or 'stop', not "
                              f"'{self.action}'")

    def run(self):
        start_item = self.experiment.bitsi_background
        if start_item is None:
            verb = 'stop' if self.action == 'stop' else 'wait for'
            raise OSException(
                f"'{self.name}' has nothing to {verb}: "
                f"no `bitsi_collect_buttons` item collects buttons in the "
                f"background. Each of them needs one end item after it")
        # Also in dummy mode, so that a dummy test fails like the lab
        if start_item.endless and self.action == 'wait':
            raise OSException(
                f"'{self.name}' would wait forever: '{start_item.name}' "
                f"collects buttons without end (number of responses and "
                f"timeout infinite). Set Action to 'stop' instead")
        self.set_item_onset()
        self.experiment.bitsi_background = None
        start_item.finish(self.action == 'stop')


class QtBitsiCollectButtonsEnd(BitsiCollectButtonsEnd, QtModeIcon):

    icon_var = 'action'
    icon_suffixes = {'stop': 'stop'}

    def __init__(self, name, experiment, script=None):
        BitsiCollectButtonsEnd.__init__(self, name, experiment, script)
        QtModeIcon.__init__(self, __file__)
