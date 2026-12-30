#!/usr/bin/env python3
"""Read-only replay of the marked GPU0 PM experiment, not a generic decoder."""
import re
import sys
from pathlib import Path
from itertools import product


def check(condition, message):
    if not condition:
        raise ValueError(message)


def replay(text):
    counts = re.search(r'entries-in-buffer/entries-written: (\d+)/(\d+)', text)
    check(counts and counts[1] == counts[2] and 'LOST EVENTS' not in text, 'incomplete trace')
    rows = re.findall(r'-(\d+)\s+\[\d+\].*?\d+\.\d+: (.*)', text)
    check(len(rows) == int(counts[1]), 'unparsed events')
    marks = ['FLR', 'after-reset cap=7fc00 ctrl=801', 'before-unbind cap=7fc00 ctrl=801',
             'unbind-vfio', 'unbound cap=7fc00 ctrl=e01', 'rebind-vfio', 'rebound cap=7fc00 ctrl=e01']
    hits = [(i, pid, line.split(': ', 1)[1]) for i, (pid, line) in enumerate(rows)
            if line.startswith('tracing_mark_write: ')]
    selected = [h for h in hits if h[2] in marks]
    check([h[2] for h in selected] == marks and len({h[1] for h in selected}) == 1, 'markers')
    start, after, before, detach, free, bind, end = [h[0] for h in selected]
    pid = selected[0][1]
    writes = [i for i, (task, line) in enumerate(rows) if task == pid and
              re.search(r'^ctrl: .*pci_write_config_dword.*where=3008 val=0xe01$', line)]
    check(sum(start < i < after for i in writes) == 1, 'reset write')
    phase = 0
    pairs = 0
    for i in range(detach+1, free):
        task, line = rows[i]
        if task != pid:
            continue
        if line.startswith('rpm_resume: 0000:05:00.0 '):
            phase = 1
        elif line.startswith('pci_pm_runtime_resume '):
            phase = 2 if phase == 1 else 0
        elif line.startswith('pci_restore_state <-pci_pm_runtime_resume'):
            phase = 3 if phase == 2 else 0
        elif line.startswith('rpm_suspend:'):
            phase = 0
        elif i in writes:
            check(phase == 3, 'unpaired write')
            pairs += 1
            phase = 0
    check(pairs == 2, 'expected two correlated attempts')
    return pairs


def restore(saved, mask_ready, resume, needs_resume):
    # Hypotheses, not a simulation of GPU internals. A consumed save is not reusable.
    attempt = saved
    accepted = attempt and mask_ready and (resume or not needs_resume)
    return False, attempt, 0xe01 if accepted else 0x801


def model():
    for saved, ready, resume, needs in product((False, True), repeat=4):
        consumed, attempt, ctrl = restore(saved, ready, resume, needs)
        check(attempt == saved and not consumed, 'state_saved gate')
        if not saved or not ready:
            check(ctrl == 0x801, 'premature selection')
        check(not restore(consumed, True, True, needs)[1], 'duplicate restore')
    for needs in (False, True):
        check(restore(True, False, False, needs)[2] == 0x801, 'reset')
        check(restore(True, True, True, needs)[2] == 0xe01, 'resume')
    check([restore(True, True, False, n)[2] for n in (False, True)] == [0xe01, 0x801], 'D0 contrast')


if __name__ == '__main__':
    model()
    print('16 ordering cases passed; both hypotheses fit the endpoints')
    if len(sys.argv) == 2:
        print(replay(Path(sys.argv[1]).read_text()), 'correlated detach writes; no per-write BDF or result')
