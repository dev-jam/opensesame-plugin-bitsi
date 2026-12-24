# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from ..bitsi_item import BitsiResponseItem


class BitsiCollectButtonsFg(BitsiResponseItem):

    def run(self):
        self._t0 = self.set_item_onset()
        if self.dummy_mode:
            self._collect_dummy()
        else:
            self._finish_collecting(self._start_collecting())
