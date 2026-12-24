# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - stops the background collection of button responses"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "text",
        "label": "Ends the collection of the bg start item now, and logs the responses until now."
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
