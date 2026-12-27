# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](http://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.0.0] - 2026-12-27

- changed: the four items that collect responses are now two. bitsi_collect_buttons (before: bitsi_collect_buttons_fg and _bg_start) has the setting *Run in the background*, bitsi_collect_buttons_end (before: _bg_wait and _bg_stop) the setting *Action* with wait or stop. Experiments made with 1.0.0 or 1.0.1 open and run as they are, and are saved with the new items; item names and log variables stay the same. An experiment saved with this version can't be used with an older version
- added: both settings can come from a variable, e.g. of a loop
- added: the icon of these items in the overview shows the mode: foreground or background, wait or stop

## [1.0.1] - 2026-12-27

- fixed: when a button was really pressed and released within the debounce time (10 ms), and another button came just after it, the responses were not in the order of their times, and an item for one response got two

## [1.0.0] - 2026-12-26

- added: first version, a new plugin for the BITSI buttonboxes that replaces opensesame-plugin-radboudbox for new experiments. A separate process owns the port of the box and timestamps every button when it arrives
- added: items bitsi_init, bitsi_collect_buttons_fg, bitsi_collect_buttons_bg_start, bitsi_collect_buttons_bg_wait, bitsi_collect_buttons_bg_stop, bitsi_send_trigger and bitsi_send_control

[Unreleased]: https://github.com/dev-jam/opensesame-plugin-bitsi/compare/2.0.0...HEAD
[2.0.0]: https://github.com/dev-jam/opensesame-plugin-bitsi/compare/1.0.1...2.0.0
[1.0.1]: https://github.com/dev-jam/opensesame-plugin-bitsi/compare/1.0.0...1.0.1
[1.0.0]: https://github.com/dev-jam/opensesame-plugin-bitsi/releases/tag/1.0.0
