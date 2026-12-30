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
    for i in range(45):
        expected = 2 if i == 0 else 1 if 26 <= i <= 34 else 0
        actual = run(i)
        if actual != expected:
            failures.append((i, expected, actual))
    if failures:
        raise SystemExit(f'Failed (scenario, expected writes, actual): {failures}')
    print('45 mocked driver scenarios passed (probe, reset callbacks, cleanup)')
