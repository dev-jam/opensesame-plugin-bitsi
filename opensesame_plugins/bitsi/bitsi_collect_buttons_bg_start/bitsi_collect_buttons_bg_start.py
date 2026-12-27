# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from ..bitsi_collect_buttons.bitsi_collect_buttons import (
    BitsiCollectButtons, QtBitsiCollectButtons)


class BitsiCollectButtonsBgStart(BitsiCollectButtons):

    def reset(self):
        super().reset()
        # Saved as this type
        self.item_type = 'bitsi_collect_buttons'
        self.var.run_in_background = 'yes'


class QtBitsiCollectButtonsBgStart(BitsiCollectButtonsBgStart,
                                   QtBitsiCollectButtons):

    pass
