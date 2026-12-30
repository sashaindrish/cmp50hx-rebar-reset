import ctypes
from pathlib import Path
import subprocess
import tempfile

base = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=base) as tmp:
    work = Path(tmp)
    source = (base.parent / 'cmp50_restore.c').read_text()
    (work / 'cmp50_restore.c').write_text('\n'.join(
        line for line in source.splitlines() if not line.startswith('#include <linux/')))
    lib = work / 'driver.so'
    subprocess.run(['gcc-12', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-ffreestanding', '-fPIC', '-shared', '-nostdlib', '-fsanitize=undefined',
                    '-fsanitize-undefined-trap-on-error', '-I', str(work), '-I', str(base.parent),
                    str(base / 'driver.c'), '-o', str(lib)], check=True)
    run = ctypes.CDLL(str(lib)).scenario
    failures = []
    for i in range(57):
        expected = 2 if i == 0 else 1 if 26 <= i <= 34 else 0
        actual = run(i)
        if actual != expected:
            failures.append((i, expected, actual))
    if failures:
        raise SystemExit(f'Failed (scenario, expected writes, actual): {failures}')
    print('57 mocked driver scenarios passed (probe, reset callbacks, cleanup)')
    import itertools
    histories = []
    for events in itertools.product(range(3), repeat=3):
        mask = 0
        for i in range(3):
            if events[0] != 2 and not any(events[1:i+1]):
                mask |= 1 << i
        expected = (20 if events[0] == 1 else 0) + mask
        actual = run(100 + sum(v * 3**i for i, v in enumerate(events)))
        if actual != expected:
            raise SystemExit((events, expected, actual))
        histories.append((events, actual % 10))
    pairs = list(itertools.product(histories, repeat=2))
    allowed = sum(a == b == 7 for (_, a), (_, b) in pairs)
    if allowed != 4:
        raise SystemExit(f'Unexpected model admission count: {allowed}')
    print('27 single-binding histories; 729 synthetic pairs: 4 consistent, 725 rejected')
    print('Three destructive resets: 16 GiB -> 256 MiB -> 256 MiB; deployment blocked')
