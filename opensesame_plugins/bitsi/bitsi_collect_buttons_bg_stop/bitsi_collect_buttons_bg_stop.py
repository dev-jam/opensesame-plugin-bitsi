# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from ..bitsi_collect_buttons_end.bitsi_collect_buttons_end import (
    BitsiCollectButtonsEnd, QtBitsiCollectButtonsEnd)


class BitsiCollectButtonsBgStop(BitsiCollectButtonsEnd):

    def reset(self):
        super().reset()
        # Saved as this type
        self.item_type = 'bitsi_collect_buttons_end'
        self.var.action = 'stop'


class QtBitsiCollectButtonsBgStop(BitsiCollectButtonsBgStop,
                                  QtBitsiCollectButtonsEnd):

    pass
