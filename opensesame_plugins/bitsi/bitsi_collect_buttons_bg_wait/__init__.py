# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

# The item type before 2.0.0, only to open experiments made with it
from .. import bitsi_collect_buttons_end as new_type

__doc__ = new_type.__doc__
category = new_type.category
controls = new_type.controls
# Not in the item toolbar
modes = []


def supports(experiment):
    """Not in the menu Append new item (OpenSesame 4)."""
    return False
