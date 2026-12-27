# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""BITSI - collects button responses in the foreground or background"""

from .. import __version__

# The category determines the group for the plugin in the item toolbar
category = "BITSI"
# Defines the GUI controls
controls = [
    {
        "type": "line_edit",
        "var": "allowed_responses",
        "label": "Allowed responses",
        "name": "line_edit_allowed_responses",
        "info": "e.g. A;B;S. Empty: all"
    }, {
        "type": "line_edit",
        "var": "correct_response",
        "label": "Correct response",
        "name": "line_edit_correct_response",
        "info": "e.g. A, or A;B"
    }, {
        "type": "line_edit",
        "var": "timeout",
        "label": "Timeout (ms)",
        "name": "line_edit_timeout",
        "info": "In ms, or 'infinite'"
    }, {
        "type": "line_edit",
        "var": "number_of_responses",
        "label": "Number of responses (1 or more, or infinite)",
        "name": "line_edit_number_of_responses",
        "info": "infinite: all until the timeout"
    }, {
        "type": "checkbox",
        "var": "run_in_background",
        "label": "Run in the background",
        "name": "checkbox_run_in_background"
    }, {
        "type": "text",
        "label": "<b>Foreground:</b> the item waits for the responses, or until the timeout, before the next item starts.<br><b>Background:</b> the next item starts immediately. A collect buttons end item ends the collection and logs the responses."
    }, {
        "type": "text",
        "label": "<small><b>Note:</b> a BITSI init item at the start of the experiment is needed</small>"
    }, {
        "type": "text",
        "label": f"<small>BITSI plugin version {__version__}</small>"
    }
]
