# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.exceptions import OSException
from ..bitsi_item import BitsiResponseItem


class BitsiCollectButtonsBgStart(BitsiResponseItem):

    background = True

    def run(self):
        other = self.experiment.bitsi_background
        if other is not None:
            raise OSException(
                f"'{other.name}' still collects buttons in the background: "
                f"end it with a `bitsi_collect_buttons_bg_wait` or a "
                f"`bitsi_collect_buttons_bg_stop` item before '{self.name}' "
                f"starts")
        self._t0 = self.set_item_onset()
        # Only a bg stop item can end it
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
        """Called by the bg wait or bg stop item. When that comes in the next
        cycle of a loop, this item has been prepared for its next run already:
        the responses are scored with the settings of the run they belong to.
        """
        if self.dummy_mode:
            return
        prepared = self._t0, self._correct_responses
        self._t0, self._correct_responses = self._scoring
        try:
            self._finish_collecting(self._collection, stop)
        finally:
            self._t0, self._correct_responses = prepared
