# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - waits until the background collection of button responses has finished"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "text",
        "label": "Waits until the bg start item has its responses, or until its timeout, and logs them."
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
