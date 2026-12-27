# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - waits for or stops the background collection of button responses"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "combobox",
        "var": "action",
        "label": "Action",
        "name": "combobox_action",
        "options": ["wait", "stop"]
    }, {
        "type": "text",
        "label": "<b>wait:</b> until the collect buttons item in the background has its responses, or until its timeout.<br><b>stop:</b> ends its collection now. Both log the responses until then."
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
