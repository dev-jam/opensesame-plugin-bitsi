# OpenSesame Plugin: BITSI

*An OpenSesame plugin for the BITSI buttonbox of the Radboud University: button responses, sound and voice key, and triggers to data acquisition systems.*

Copyright (C) 2026 Bob Rosbag

The BITSI (Radboud Buttonbox) is developed by Pascal de Water, Technical Support Group, Radboud University, Social Sciences.


## About

The BITSI is a USB buttonbox. It sends `A` to `H` when a button is pressed and `a` to `h` when it is released, `S` for the sound key and `V` for the voice key, and it has a marker output for triggers. For more information: <https://tsgdoc.socsci.ru.nl/index.php/ButtonBox>

This plugin replaces [opensesame-plugin-radboudbox](https://github.com/dev-jam/opensesame-plugin-radboudbox) for new experiments. Its items have other names, so both can be installed; an experiment uses one of them, because only one program can open the port of the box.

The box doesn't send times. In this plugin a separate process owns the port of the box and timestamps each button when it arrives, so nothing that the experiment does at that moment (drawing, loading, an inline script) makes the timestamp late. Collections in the foreground and in the background use the same timestamps.

The plugin has five items:

- **bitsi_init** opens the box. Put it at the start of the experiment, once.
- **bitsi_collect_buttons** collects responses. In the foreground (the default) it waits for the responses, or until the timeout, before the next item starts. With *Run in the background* the next item starts immediately.
- **bitsi_collect_buttons_end** ends a collection in the background and logs its responses. *Action* wait waits until that item has its responses, or until its timeout; stop ends it at once, with the responses until then.
- **bitsi_send_trigger** sends a trigger to e.g. an EEG system, optionally as a pulse.
- **bitsi_send_control** sends another command to the box, e.g. *Detect Sound* or *Analog In 1*.

The icon of a collect buttons item in the overview shows whether it runs in the background, and that of an end item its action.

**Merged items (2.0.0).** Before 2.0.0 there were four items to collect responses: bitsi_collect_buttons_fg, _bg_start, _bg_wait and _bg_stop. Experiments made with 1.0.0 or 1.0.1 open and run as they are, and are saved with the new items. An experiment saved with 2.0.0 or later can't be used with an older version.


## Installation

    pip install opensesame-plugin-bitsi

The plugin needs OpenSesame 4.0 or 4.1 (Python 3.10 or later) and [pyserial](https://pypi.org/project/pyserial/), which is installed with it. It supports Linux and Windows, and the backends *legacy*, *xpyriment* and *psycho*.


## Collecting responses

**Responses.** *Allowed responses* are the characters that the item collects, separated by `;`: `A` to `H` for a press, `a` to `h` for a release, `S` and `V` for the sound and voice key. Empty is all of them. Responses are case sensitive.

**Number of responses.** The item collects up to this number of responses within the timeout; *infinite* collects all of them until the timeout. The timeout is the time for all responses together. The first response is the response of the item, which OpenSesame scores and counts in its feedback variables (`acc`, `avg_rt`, ...), as those of keyboard_response.

**No response.** A timeout is logged as `None`, and is correct when *Correct response* is `None` (e.g. no-go trials).

**Early responses.** Only responses from the onset of the item count. What came between the end of the previous collection and the onset is logged as early responses. A collection ends with its last response (when the number of responses is reached), at its timeout or when an end item stops it.

**Bounces.** The contacts of a button can bounce: one press then gives several presses and releases within a few ms. *Debounce time* of the init item (default 10 ms, 0 is off) drops a change of a button within this time of its previous change, together with the change that undoes it. The time of a press stays that of its first contact. A real press or release that is followed by nothing within this time is kept.

**Waiting.** While an item waits for the box, OpenSesame doesn't read the keyboard: Escape doesn't pause or stop the experiment then. Use a timeout when nobody may press, or the Kill button of OpenSesame.

**Background.** Each collect buttons item that runs in the background needs one end item after it, which logs the responses: until then the variables below are not set. The end item can be in another sequence or loop. With *Number of responses* and *Timeout* both infinite, only an end item with *Action* stop can end the collection. An item can collect in the foreground during a background collection when their allowed responses are different, e.g. `A;E` in the background and `S` in the foreground; the same responses in both are an error.

| Variable | Value |
|---|---|
| `response_[item]`, `response_time_[item]`, `correct_[item]` | the first response, as in OpenSesame's own response items |
| `time_response_[item]` | when the first response came |
| `responses_[item]`, `time_responses_[item]` | all responses and their times, separated by `;` (e.g. `A;a;B`) |
| `early_responses_[item]`, `time_early_responses_[item]` | the early responses and their times |
| `bounces_[item]` | how many bounces of the item's buttons were dropped |

Times are in ms on the clock of the experiment, as `time_[item]`: whole ms with the backends legacy and xpyriment, whose clock counts whole ms, and with decimals with psycho. More decimals are not more precision: a response reaches the computer over USB, which adds up to about 1 ms (the BITSI 2015 up to its latency timer).


## Timing

Measured with both boxes on one computer, with Linux and with Windows 11, with the backends legacy and psycho, while the experiment did nothing, slept or was busy (20,000 measurements per system):

- A trigger left the computer at most 0.4 ms after the item sent it, typically less than 0.1 ms.
- A question to the box and its answer (over USB, both ways) took typically 0.1 to 0.2 ms with a BITSI 2018 and 1.1 to 1.3 ms with a BITSI 2015. A busy experiment made no difference.

On Windows, switch off what can run in between, such as Windows Update: with a normal Windows about 1 in 1000 measurements was 4 ms late, also without this plugin.


## Triggers and commands

**bitsi_send_trigger** sets the marker output to a value from 0 to 255. In pulse mode it sets 0 again after the pulse time, and the next item starts after that. `time_[item]` is the moment just before the value was written to the port. It works on all boxes in both modes.

**bitsi_send_control** needs a box in extended mode:

| Command | Sends | BITSI 2015, firmware 2014 | BITSI 2015, firmware 2018 | BITSI 2018 | Notes |
|---|---|---|---|---|---|
| Calibrate Sound / Voice | `C S` / `C V` | yes | yes | yes | the item waits 1000 ms: be silent |
| Detect Sound / Voice | `D S` / `D V` | yes | yes | yes | the box sends `S` / `V` once; collect it with an item with allowed response `S` or `V` |
| Marker Out | `M` value | yes | yes | yes | the output keeps the value until the next marker |
| Pulse Out | `P` value | no | yes | yes | value for the pulse time, then 0 (default 100 ms) |
| Pulse Time | `X` ms | no | yes | yes | pulse time of Pulse Out, 0-255 ms |
| Analog Out 1 / 2 | `Y` / `Z` value | yes | yes | yes | 0-255 |
| Tone | `T` | yes | yes | yes | beep of 100 ms |
| Analog In 1-4 | `A 1`-`A 4` | yes | yes | yes | logged as `analog_in_[item]` |
| LEDs Off / Input / Output | `L X` / `L I` / `L O` | Off and Output | yes | no effect | Input: the LEDs show the buttons; Output: the markers |

The table follows the sources of the firmware. Pulse Out and Pulse Time are an error on a box with the 2014 firmware.


## Buttonboxes

| | BITSI 2015 | BITSI 2018 |
|---|---|---|
| Board | Arduino Duemilanove, FTDI USB (0403:6001) | Teensy 3.6 (USB vendor 16C0) |
| Port on Linux | /dev/ttyUSB* | /dev/ttyACM* |
| Simple mode | hold A+H while connecting | hold A+E while connecting |
| Extended mode | hold B+H while connecting | hold B+E while connecting |

**Mode.** The box keeps its mode (simple or extended) itself. *Bitsi Extended Mode* of the init item must match it: a box in the other mode sends wrong triggers. Init checks this with the ID string that the box sends when it starts, and raises an error when the modes differ. When a box sends no ID string, init restarts it by closing its port for a second; without an ID string after that, the mode can't be checked, and there is a warning.

**Port.** With *autodetect*, init takes the buttonbox (an FTDI, Arduino or Teensy USB device) that was connected last. Other USB serial devices, such as the serial port of an audio interface, are skipped. A *Device id* takes that position in the list of all USB serial devices (0 is the device connected last). To choose a port yourself, set *Port*, e.g. `/dev/ttyUSB0` or `COM3`. With two buttonboxes on one computer, always set *Port*: a BITSI 2018 restarts after each run and then counts as connected last, so the positions of the boxes can change between runs. On Linux, a name in `/dev/serial/by-id/` always means the same box.

**Linux: access to the port.** Your account needs access to the port: on Debian and Ubuntu add it to the group `dialout`.

**Box restarts or disconnects.** When the connection is lost, the next item that uses the box stops the experiment with an error. When a BITSI 2015 restarts during the experiment there is a warning with the time: responses around that time can be missing.


## Port settings

Init checks the settings of the port that make the timing of a box wrong. A wrong setting stops the experiment with an error that lists the settings and says how to correct them. *Wrong port settings* set to *warning* writes the same text to the log and continues: use it only for tests.

| Setting | Box | Must be |
|---|---|---|
| Latency timer (Windows, Linux) | BITSI 2015 | 1 ms (default 16 ms: responses up to 16 ms late) |
| Receive and Transmit (Windows) | BITSI 2015 | 64 bytes |
| Minimum Read and Write Timeout (Windows) | BITSI 2015 | 0 ms |
| Use FIFO buffers (Windows) | BITSI 2018 | off |
| Receive and Transmit Buffer (Windows) | BITSI 2018 | Low (1); set these before switching the FIFO buffers off |
| COM port number (Windows) | both | COM1 to COM9 |

On Windows they are in the Device Manager: Ports (COM & LPT), the port of the box, Port Settings, Advanced. After changing a COM port number, disconnect the box and connect it again, or restart the computer: until then the port may not exist under its new name. Two boxes can't have the same number. On Linux the latency timer is `/sys/bus/usb-serial/devices/ttyUSB0/latency_timer`; it is 16 ms again each time the box is connected, so set it with a udev rule (the error gives the commands).

**ModemManager (Linux).** ModemManager can open the port of a BITSI 2018 and send modem commands to it when the box is connected. When it runs and no udev rule makes it ignore the box, init writes a warning with a rule that does.

**Log variables.** Init sets these variables (`NA` in dummy mode and for settings that the box or the system doesn't have, `unknown` when they can't be read):

| Variable | Value |
|---|---|
| `bitsi_type` | `BITSI 2015` or `BITSI 2018` (by the USB vendor id) |
| `bitsi_port` | e.g. `COM3` or `/dev/ttyUSB0` |
| `bitsi_driver` | e.g. `FTSER2K` or `usbser` (Windows), `ftdi_sio` or `cdc_acm` (Linux) |
| `bitsi_id_string` | the ID string of the box (mode and firmware) |
| `bitsi_port_settings` | `correct`, `incorrect` or `unknown` |
| `bitsi_latency_timer` | ms (BITSI 2015) |
| `bitsi_receive_bytes`, `bitsi_transmit_bytes` | USB transfer sizes (BITSI 2015, Windows) |
| `bitsi_min_read_timeout`, `bitsi_min_write_timeout` | ms (BITSI 2015, Windows) |
| `bitsi_use_fifo_buffers` | `on` or `off` (BITSI 2018, Windows) |
| `bitsi_receive_buffer`, `bitsi_transmit_buffer` | 1 (Low) to 14 or 16 (High) (BITSI 2018, Windows) |
| `bitsi_modemmanager` | `not running`, `does not use the box` or `may use the box` (BITSI 2018, Linux) |


## Dummy mode

With *Dummy Mode* of the init item the experiment runs without a box: the keys A to H, S and V are the responses, and triggers and commands are not sent. The settings are checked as with a box. A collect buttons item in the background then waits for the keys itself, because the keyboard can't be read in the background.


## Inline scripts

`exp.bitsi` is the open box (`None` in dummy mode). `exp.bitsi.write(b'M\x05')` writes bytes in one go and returns the time at which that happened, on the clock of the experiment.


## Tests

The tests run on Linux with a fake box on a pseudo terminal, so they need no hardware:

    pip install pytest
    python -m pytest tests

`python tests/fake_box.py` starts such a box to try the plugin in OpenSesame: set *Port* to the name it prints.


## License

This plugin is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version (GPL-3.0-or-later).

The full license text is in the file `COPYING`, and is also available at <https://www.gnu.org/licenses/gpl-3.0.html>.
