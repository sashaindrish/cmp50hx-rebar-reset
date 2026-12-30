#!/usr/bin/env python3
"""Offline second phase only. Never bind, reset or start a VM here."""
from pathlib import Path
import argparse
import subprocess as sp
import struct

GPU = Path('/sys/bus/pci/devices/0000:05:00.0')


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def validate(cfg, resources, selected):
    def reg(pos):
        return struct.unpack_from('<I', cfg, pos)[0]
    require(reg(0) == 0x1e0910de and reg(0x2c) == 0x155410de, 'device identity')
    require(not reg(4) & 4, 'bus mastering')
    require(reg(0xbb0) & 0xffff == 0x15 and reg(0xbb8) == 0x460, 'ReBAR layout')
    ctrl = reg(0xbc0)
    require(reg(0xbbc) == 0x7fc00 and ctrl in (0x801, 0xe01) and
            (selected is None or ctrl == (0xe01 if selected else 0x801)),
            f'BAR1 CAP/CTRL {reg(0xbbc):#x}/{ctrl:#x}')
    spans = []
    for i, size in [(0, 16 << 20), (1, 16 << 30), (3, 32 << 20)]:
        start, end = resources[i]
        lo = reg(16+4*i)
        addr = (lo & ~15) | ((reg(20+4*i) << 32) if i else 0)
        require(lo & 15 == (12 if i else 0) and start == addr and start > 0 and
                start % size == 0 and end == start+size-1, f'BAR{i} layout')
        require(all(end < a or start > b for a,b in spans), 'overlap')
        spans.append((start,end))
    return (spans, ctrl == 0xe01) if selected is None else spans


def inspect(selected):
    require(sp.check_output(['qm','status','1003']).strip() == b'status: stopped', 'VM not stopped')
    require(GPU.resolve().parent.name == '0000:00:03.0' and
            (GPU/'iommu_group').resolve().name == '88', 'topology')
    require(not (GPU/'driver').is_symlink() and (GPU/'enable').read_text().strip() == '0', 'device in use')
    require((GPU/'driver_override').read_text().strip() == 'vfio-pci', 'unexpected override')
    require(int((GPU/'resource1_resize').read_text(), 16) == 0x7fc0, 'size mask')
    rows = [tuple(int(v,16) for v in x.split()[:2]) for x in (GPU/'resource').read_text().splitlines()]
    return validate((GPU/'config').read_bytes(), rows, selected)


def resize(read, write):
    before, ready = read(None)
    if not ready:
        require(read(False) == before, 'BAR moved before resize')
        write('14')
    after = read(True)
    require(before == after, 'BAR moved; keep VM stopped for inspection')
    return after


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-offline', action='store_true')
    args = parser.parse_args()
    if args.apply_offline:
        print('Verified 16 GiB:', resize(inspect, (GPU/'resource1_resize').write_text))
    else:
        print('Preconditions only (ranges, already selected):', inspect(None))
