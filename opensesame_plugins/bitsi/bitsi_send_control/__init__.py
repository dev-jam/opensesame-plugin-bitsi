# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - sends a control command to the buttonbox"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "combobox",
        "var": "command",
        "label": "Select Command",
        "options": [
            "Calibrate Sound",
            "Calibrate Voice",
            "Detect Sound",
            "Detect Voice",
            "Marker Out",
            "Pulse Out",
            "Pulse Time",
            "Analog Out 1",
            "Analog Out 2",
            "Tone",
            "Analog In 1",
            "Analog In 2",
            "Analog In 3",
            "Analog In 4",
            "LEDs Off",
            "LEDs Input",
            "LEDs Output"
        ],
        "name": "combobox_command"
    }, {
        "type": "line_edit",
        "var": "command_value",
        "label": "Command Value",
        "name": "line_edit_command_value",
        "info": "0-255 (Pulse Time: ms), for commands with a value"
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
