#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname "$0")"
KDIR=${KDIR:-/lib/modules/$(uname -r)/build}
for module in observer restore; do
    make -C "$KDIR" M="$PWD/$module" CC=gcc-12 HOSTCC=gcc-12 W=1 KCFLAGS=-Werror modules
done
gcc-12 -Wall -Wextra -Werror -fanalyzer -ffreestanding -fPIC -shared -nostdlib restore/tests/sim.c -o restore/tests/sim.so
python3 restore/tests/check.py
python3 restore/tests/driver.py
python3 restore/tests/model.py
PYTHONPATH=restore python3 -B restore/tests/test_offline.py
python3 check-pm.py
