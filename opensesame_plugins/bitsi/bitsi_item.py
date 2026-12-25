# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

from libopensesame.base_response_item import BaseResponseItem
from libopensesame.exceptions import OSException
from libopensesame.item import Item
from libopensesame.oslogging import oslogger
from openexp.keyboard import Keyboard

from .bitsi_io import RESPONSES


class BitsiItem(Item):
    """Base class of the BITSI items."""

    def _check_init(self):
        """Checks for the init item and reads its settings."""
        if not hasattr(self.experiment, 'bitsi_dummy_mode'):
            raise OSException('You should have one instance of `bitsi_init` '
                              'at the start of your experiment')
        self.dummy_mode = self.experiment.bitsi_dummy_mode
        self.verbose = self.experiment.bitsi_verbose

    def _prepare_checkbox(self, var, label):
        """Returns a checkbox as a bool: any other text, e.g. from a
        variable, would silently count as no.
        """
        value = self.var.get(var)
        if value not in ('yes', 'no'):
            raise OSException(f"{label} should be 'yes' or 'no', not "
                              f"'{value}'")
        return value == 'yes'

    def _show_message(self, message):
        oslogger.debug(message)
        if self.verbose:
            print(message)


class BitsiResponseItem(BitsiItem, BaseResponseItem):
    """Base class of the items that collect responses. In dummy mode, the
    keyboard is used instead.

    The item collects up to number_of_responses responses within the
    timeout (infinite: all responses until the timeout). The first one is
    the response of the item (response_<item>, response_time_<item>,
    correct_<item>, time_response_<item>); all of them are logged in
    responses_<item> and their timestamps in time_responses_<item>,
    separated by ';' (None when there was none, as OpenSesame logs a
    timeout). early_responses_<item> and time_early_responses_<item> are
    those between the previous item that collected responses and the onset.
    """

    # True for the bg start item, which another item can end
    background = False

    # The responses count in OpenSesame's feedback variables (acc, avg_rt,
    # total_responses, ...), as those of its own response items
    process_feedback = True

    def reset(self):
        self.var.timeout = 'infinite'
        self.var.number_of_responses = 1

    def prepare(self):
        self._check_init()
        super().prepare()
        if self._timeout == 0:
            raise OSException("Timeout should be more than 0 ms or 'infinite'")
        self._number_of_responses = self._prepare_number_of_responses()

    def _prepare_number_of_responses(self):
        """Returns the number of responses to collect, or None to collect
        them until the timeout.
        """
        value = self.var.number_of_responses
        if value == 'infinite':
            # In the background a bg stop item can end it: a bg wait item
            # that would wait forever raises when it runs
            if self._timeout is None and not self.background:
                raise OSException("Number of responses 'infinite' needs a "
                                  "timeout: with timeout 'infinite' the item "
                                  "would wait forever")
            return None
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise OSException(f"Number of responses should be a whole number "
                              f"of 1 or more, or 'infinite', not '{value}'")
        return value

    def _prepare_responses(self, var):
        """Also in dummy mode: only what the box can send."""
        responses = super()._prepare_responses(var)
        for response in responses or []:
            if response == 'None' and var == 'correct_response':
                continue
            if len(response) != 1 or response not in RESPONSES:
                label = var.replace('_', ' ').capitalize()
                raise OSException(
                    f"{label}: '{response}' is not a response of the BITSI. "
                    f"Use A to H (press), a to h (release), S (sound key) and "
                    f"V (voice key), separated by ';'")
        return responses

    def prepare_response_func(self):
        if self.dummy_mode:
            # Without allowed responses the box sends only these
            self._keys = self._allowed_responses or list(RESPONSES)
            self._keyboard = Keyboard(self.experiment, keylist=self._keys,
                                      timeout=self._timeout)
            return self._keyboard.get_key

    def response_matches(self, test, ref):
        """A timeout (None) matches the correct response None, as in
        keyboard_response. In dummy mode a key matches its synonyms (a and
        A), as in keyboard_response; the buttons of the box are case
        sensitive (A press, a release).
        """
        if test is None:
            return 'None' in ref
        if self.dummy_mode:
            return any(r in self._keyboard.synonyms(test) for r in ref)
        return test in ref

    def var_info(self):
        # BaseResponseItem lists response, correct, acc, avg_rt, ...
        return super().var_info() + [
            (f'{name}_{self.name}', '[Depends on response]') for name in (
                'time_response', 'responses', 'time_responses',
                'early_responses', 'time_early_responses', 'bounces')]

    def _start_collecting(self):
        self._show_message('Start collecting buttons')
        return self.experiment.bitsi.collect(
            self._allowed_responses or RESPONSES, self._t0, self._timeout,
            self._number_of_responses)

    def _finish_collecting(self, collection, stop=False):
        """Waits until the collection is done (or stops it) and processes
        its responses.
        """
        end = self.experiment.bitsi.finish(collection, stop)
        self._process_responses(collection.responses, end, collection.early,
                                collection.bounces)

    def _collect_dummy(self):
        """Collects the responses from the keyboard."""
        self._show_message('Dummy mode on, using keyboard')
        self._keyboard.flush()
        responses = []
        while True:
            timeout = self._timeout
            if timeout is not None:
                timeout = max(0, self._t0 + timeout - self.clock.time())
            key, t = self._keyboard.get_key(keylist=self._keys,
                                            timeout=timeout)
            if key is None:
                break
            responses.append((key, t))
            if len(responses) == self._number_of_responses:
                break
        self._process_responses(responses, t)

    def _process_responses(self, responses, end, early=(), bounces=0):
        """The first response is the response of the item; end: when the
        item stopped collecting, the time of a timeout.
        """
        response, t = responses[0] if responses else (None, end)
        self.process_response((response, t))
        self.experiment.var.set(f'time_response_{self.name}', t)
        self._log_responses('responses', responses)
        self._log_responses('early_responses', early)
        self.experiment.var.set(f'bounces_{self.name}', bounces)
        if response is None:
            self._show_message('No response')
        else:
            self._show_message(
                f"Responses: {';'.join(r for r, _ in responses)}, response "
                f"time of the first: {round(t - self._t0, 1)} ms")

    def _log_responses(self, name, responses):
        characters = times = None
        if responses:
            characters = ';'.join(response for response, _ in responses)
            # A whole number as OpenSesame logs time_response_<item>
            times = ';'.join(str(int(t)) if float(t).is_integer() else str(t)
                             for _, t in responses)
        self.experiment.var.set(f'{name}_{self.name}', characters)
        self.experiment.var.set(f'time_{name}_{self.name}', times)


class BitsiBackgroundControlItem(BitsiItem):
    """Base class of the items that end the background collection of a
    bitsi_collect_buttons_bg_start item, and log its responses.
    """

    # True: end it now; False: wait until it is done
    stop = False

    def prepare(self):
        super().prepare()
        self._check_init()

    def run(self):
        start_item = self.experiment.bitsi_background
        if start_item is None:
            raise OSException(
                f"'{self.name}' has nothing to {'stop' if self.stop else 'wait for'}: "
                f"no `bitsi_collect_buttons_bg_start` item collects buttons. "
                f"Each start item needs one wait or stop item after it")
        # Also in dummy mode, so that a dummy test fails like the lab
        if start_item.endless and not self.stop:
            raise OSException(
                f"'{self.name}' would wait forever: '{start_item.name}' "
                f"collects buttons without end (number of responses and "
                f"timeout infinite). Use a `bitsi_collect_buttons_bg_stop` "
                f"item instead")
        self.set_item_onset()
        self.experiment.bitsi_background = None
        start_item.finish(self.stop)
