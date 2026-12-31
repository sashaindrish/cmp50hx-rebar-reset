"""Read-only sampling of physical links for a separately initiated VM boot."""
import os
import time
from pathlib import Path


def express(data):
    offset = data[0x34]
    seen = set()
    while offset not in seen and 0x40 <= offset <= 0xcc and offset % 4 == 0:
        if data[offset] == 0x10:
            return offset
        seen.add(offset)
        offset = data[offset + 1]
    raise ValueError('PCI Express capability not found')


def fields(data):
    if len(data) != 0x34 or data[0] != 0x10:
        return 'unavailable'
    status = int.from_bytes(data[18:20], 'little')
    return (data[12] & 15, data[48] & 15, status & 15, (status >> 4) & 63, (status >> 11) & 1)


if __name__ == '__main__':
    devices = {}
    for bus in ('00:03.0', '05:00.0', '00:01.0', '01:00.0'):
        path = Path('/sys/bus/pci/devices') / ('0000:' + bus)
        fd = os.open(path / 'config', os.O_RDONLY)
        devices[bus] = fd, express(os.pread(fd, 256, 0))
    previous = {}
    start = time.monotonic()
    while time.monotonic() - start < 35:
        for bus, (fd, offset) in devices.items():
            try:
                sample = fields(os.pread(fd, 0x34, offset))
            except OSError:
                sample = 'unavailable'
            if sample != previous.get(bus):
                print(f'{time.time():.3f}', bus, sample, flush=True)
                previous[bus] = sample
        time.sleep(0.05)
