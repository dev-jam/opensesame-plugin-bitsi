# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](http://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.1] - 2026-12-27

- fixed: when a button was really pressed and released within the debounce time (10 ms), and another button came just after it, the responses were not in the order of their times, and an item for one response got two

## [1.0.0] - 2026-12-26

- added: first version, a new plugin for the BITSI buttonboxes that replaces opensesame-plugin-radboudbox for new experiments. A separate process owns the port of the box and timestamps every button when it arrives
- added: items bitsi_init, bitsi_collect_buttons_fg, bitsi_collect_buttons_bg_start, bitsi_collect_buttons_bg_wait, bitsi_collect_buttons_bg_stop, bitsi_send_trigger and bitsi_send_control

[Unreleased]: https://github.com/dev-jam/opensesame-plugin-bitsi/compare/1.0.1...HEAD
[1.0.1]: https://github.com/dev-jam/opensesame-plugin-bitsi/compare/1.0.0...1.0.1
[1.0.0]: https://github.com/dev-jam/opensesame-plugin-bitsi/releases/tag/1.0.0
