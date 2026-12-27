# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from libqtopensesame.items.qtautoplugin import QtAutoPlugin
from qtpy import QtCore, QtGui


class QtModeIcon(QtAutoPlugin):
    """GUI of the items with a mode: the icon shows the mode, also in the
    overview.
    """

    # A setting, and the suffix of the icon for one of its values; the icon
    # of the plugin is for the others
    icon_var = None
    icon_suffixes = {}

    def item_icon(self):
        # Not evaluated: a variable has no value here
        suffix = self.icon_suffixes.get(
            self.var.get(self.icon_var, _eval=False))
        if suffix is None:
            return super().item_icon()
        path = os.path.join(self.plugin_manager[self.item_type].folder,
                            f'{self.item_type}_{suffix}')
        icon = QtGui.QIcon()
        icon.addFile(f'{path}.png', QtCore.QSize(16, 16))
        icon.addFile(f'{path}_large.png', QtCore.QSize(32, 32))
        return icon

    def apply_edit_changes(self):
        applied = super().apply_edit_changes()
        self.update_item_icon()
        return applied

    def edit_widget(self):
        # Also after a change in the script
        widget = super().edit_widget()
        self.update_item_icon()
        return widget
