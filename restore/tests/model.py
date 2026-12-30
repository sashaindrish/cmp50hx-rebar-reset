import ctypes as c
import itertools
from pathlib import Path
import random
import subprocess
import tempfile

base = Path(__file__).resolve().parent
reset = (14, 0x400, 0x80000000, 0x400, 0x801)
other = (6, *reset[1:])
target = (14, 0x7fc00, 0x80000008, 0x7fc00, 0xe01)
normal = (reset, reset, target)


def cases():
    for frames in itertools.product((reset, other, target), repeat=3):
        for fail, arm, commit in itertools.product(range(4), range(2), range(2)):
            yield frames, fail, arm, commit
    for stage, field, bit in itertools.product(range(3), range(5), range(32)):
        frames = list(normal)
        row = list(frames[stage])
        row[field] ^= 1 << bit
        frames[stage] = tuple(row)
        yield frames, 3, 1, 1
    # Independent visibility of each field at the final readback.
    for row in itertools.product(*zip(other, target)):
        yield (reset, reset, row), 3, 1, 1
    # Real GPU0 after the first offline commit=1: full mask, old control.
    yield (reset, reset, (*target[:4], 0x801)), 3, 1, 1
    rng = random.Random(0x1e09)
    for _ in range(10000):
        frames = list(normal)
        stage = rng.randrange(3)
        row = list(frames[stage])
        row[rng.randrange(5)] = rng.getrandbits(32)
        frames[stage] = tuple(row)
        yield frames, 3, 1, 1


def expected(rows, fail, arm, commit):
    # Encoded as 100*reads + 10*writes + outcome.
    if not arm:
        return 0
    if fail == 0:
        return 100
    if rows[0] == target:
        return 102
    if rows[0] not in (reset, other):
        return 100
    if not commit:
        return 101
    if fail == 1 or rows[1] not in (reset, other):
        return 214
    return 323 if fail != 2 and rows[2] == target else 324


mutations = [
    ('!armed || ', '(armed && 0) || '), ('if (!commit)', 'if (commit && 0)'),
    ('CYA, 0x30', 'CYA, 0x31'), ('CFG, TARGET_CFG', 'CAP, TARGET_CFG'),
    ('s.pci_cap != 0x400 || s.ctrl', 's.ctrl'),
    ('s.cap != 0x400 || s.pci_cap != 0x400 ||', 's.cap != 0x400 ||'),
    ('s.cap != 0x400 || s.pci_cap != 0x400 ||', 's.pci_cap != 0x400 ||'),
    ('s->ctrl == TARGET_CTRL', '1'), ('s->cfg == TARGET_CFG', '1'),
    ('if (target(&s))', 'if (0)'), ('return VERIFY_FAILED;', 'return RESTORED;'),
    ('snapshot(d, &s) && target(&s)', 'snapshot(d, &s)'),
]


def check(work, src, index):
    (work / 'transition.h').write_text(src)
    lib = work / f'replay{index}.so'
    subprocess.run(['gcc-12', '-O2', '-Wall', '-Wextra', '-Werror', '-ffreestanding',
                    '-shared', '-nostdlib', '-fPIC', '-I', str(work), str(base / 'replay.c'),
                    '-o', str(lib)], check=True)
    run = c.CDLL(str(lib)).replay
    run.argtypes = [c.POINTER(c.c_uint), c.c_uint, c.c_int, c.c_int]
    for n, args in enumerate(cases(), 1):
        frames, fail, arm, commit = args
        got = run((c.c_uint * 15)(*itertools.chain(*frames)), fail, arm, commit)
        want = expected(*args)
        if got != want:
            if index:
                return
            raise SystemExit(f'case {n}: {args}, expected {want}, got {got}')
    if index:
        raise SystemExit(f'Undetected mutation {index}: {mutations[index-1]}')
    print(f'{n} replay cases passed (seed 0x1e09)')


with tempfile.TemporaryDirectory() as tmp:
    source = (base.parent / 'transition.h').read_text()
    check(Path(tmp), source, 0)
    for i, (old, new) in enumerate(mutations, 1):
        if source.count(old) != 1:
            raise SystemExit(f'Update mutation {i}')
        check(Path(tmp), source.replace(old, new), i)
    print(f'{len(mutations)} injected mutations detected')
