# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - sends a trigger"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "line_edit",
        "var": "value",
        "label": "Value",
        "name": "line_edit_value",
        "info": "0-255"
    }, {
        "type": "checkbox",
        "var": "pulse_mode",
        "label": "Enable Pulse Mode",
        "name": "checkbox_pulse_mode",
        "info": "Sets 0 again after the pulse time"
    }, {
        "type": "line_edit",
        "var": "pulse_time",
        "label": "Pulse Time (ms)",
        "name": "line_edit_pulse_time"
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
