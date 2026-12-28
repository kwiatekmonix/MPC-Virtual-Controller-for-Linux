#!/bin/sh
# Start the controller from the project's virtualenv. Arguments are passed on, e.g.: ./run_controller.sh --host 10.0.0.5
cd "$(dirname "$0")" || exit 1
exec .venv/bin/python mpc_virtual_controller.py --model one "$@"
