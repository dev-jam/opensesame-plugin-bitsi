# Copyright (C) 2026 Bob Rosbag <mail@bobrosbag.nl>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Runs an experiment script with OpenSesame's API, in its own process.

    python run_experiment.py <script file> <log file>

After "Unexpected"/"Expected" the last line of the output gives the error.
"""

import os
import sys

FOLDER = os.path.dirname(os.path.abspath(__file__))


def main():
    # Not the folder of the tests, as in OpenSesame
    sys.path[0] = os.path.dirname(FOLDER)
    from libopensesame.exceptions import OSException
    from libopensesame.experiment import Experiment
    with open(sys.argv[1]) as f:
        script = f.read()
    experiment = Experiment('test', script, logfile=sys.argv[2],
                            experiment_path=os.path.dirname(sys.argv[2]))
    try:
        experiment.run()
    except Exception as e:
        kind = 'Expected' if isinstance(e, OSException) else 'Unexpected'
        print(f'\n{kind} {type(e).__name__}: {e}', flush=True)
        experiment.end()
        sys.exit(3)
    finally:
        sys.stdout.flush()


if __name__ == '__main__':
    main()
