# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.exceptions import OSException
from ..bitsi_item import BitsiResponseItem
from ..qt_mode_icon import QtModeIcon


class BitsiCollectButtons(BitsiResponseItem):

    def reset(self):
        super().reset()
        self.var.run_in_background = 'no'

    def prepare(self):
        self.background = self._prepare_checkbox('run_in_background',
                                                 'Run in the background')
        super().prepare()

    def run(self):
        if self.background:
            self._run_background()
            return
        self._t0 = self.set_item_onset()
        if self.dummy_mode:
            self._collect_dummy()
        else:
            self._finish_collecting(self._start_collecting())

    def _run_background(self):
        other = self.experiment.bitsi_background
        if other is not None:
            raise OSException(
                f"'{other.name}' still collects buttons in the background: "
                f"end it with a `bitsi_collect_buttons_end` item before "
                f"'{self.name}' starts")
        self._t0 = self.set_item_onset()
        # Only an end item with action stop can end it
        self.endless = self._number_of_responses is None and \
            self._timeout is None
        if self.dummy_mode:
            # The keyboard can't be read in the background: collect the
            # responses now
            if self.endless:
                self._show_message('Dummy mode: number of responses and '
                                   'timeout infinite, collecting one key')
                self._number_of_responses = 1
            self._collect_dummy()
        else:
            self._collection = self._start_collecting()
            self._scoring = self._t0, self._correct_responses
        self.experiment.bitsi_background = self

    def finish(self, stop):
        """Called by the end item. When that comes in the next cycle of a
        loop, this item has been prepared for its next run already: the
        responses are scored with the settings of the run they belong to.
        """
        if self.dummy_mode:
            return
        prepared = self._t0, self._correct_responses
        self._t0, self._correct_responses = self._scoring
        try:
            self._finish_collecting(self._collection, stop)
        finally:
            self._t0, self._correct_responses = prepared


class QtBitsiCollectButtons(BitsiCollectButtons, QtModeIcon):

    icon_var = 'run_in_background'
    icon_suffixes = {'yes': 'background'}

    def __init__(self, name, experiment, script=None):
        BitsiCollectButtons.__init__(self, name, experiment, script)
        QtModeIcon.__init__(self, __file__)
