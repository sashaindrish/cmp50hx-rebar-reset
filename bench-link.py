"""Compare synchronous pageable and pinned CUDA copies on idle CMP cards."""
import ctypes as c
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.request import urlopen
from zlib import crc32

cuda = c.CDLL('libcuda.so.1')
size = 16 << 20


def call(name, *args):
    rc = getattr(cuda, name)(*args)
    if rc:
        raise RuntimeError(name, rc)


def guard():
    with urlopen('http://127.0.0.1:11451/status', timeout=4) as response:
        state = json.load(response)
    if not state['ready'] or state['busy'] or state['active'] or state['queued']:
        raise RuntimeError('panel not idle')
    if len(state['cards']) != 2 or any(not 0 < row[1] < 75 or row[-1] != 140 for row in state['cards']):
        raise RuntimeError('check cooling and limits')


def bench(bus):
    device, context, gpu = c.c_int(), c.c_void_p(), c.c_uint64()
    call('cuDeviceGetByPCIBusId', c.byref(device), bus.encode())
    call('cuCtxCreate_v2', c.byref(context), 0, device)
    try:
        call('cuMemAlloc_v2', c.byref(gpu), c.c_size_t(size))
        page, pin = c.create_string_buffer(size), c.c_void_p()
        call('cuMemAllocHost_v2', c.byref(pin), c.c_size_t(size))
        try:
            samples = {'page': [], 'pin': []}
            link = Path('/sys/bus/pci/devices') / bus / 'current_link_speed'
            for i in range(4):
                order = [('page', page), ('pin', pin)]
                for name, buf in order[::1 if i % 2 == 0 else -1]:
                    guard()
                    c.memset(buf, 42 + i, size)
                    expected = crc32(c.string_at(buf, size))
                    rates = []
                    for fn, dst, src in [('cuMemcpyHtoD_v2', gpu, buf), ('cuMemcpyDtoH_v2', buf, gpu)]:
                        call(fn, dst, src, c.c_size_t(size))
                        if dst is buf:
                            c.memset(buf, 0, size)
                        start = perf_counter()
                        for _ in range(64):
                            call(fn, dst, src, c.c_size_t(size))
                        rates.append(1 / (perf_counter() - start))
                    if crc32(c.string_at(buf, size)) != expected:
                        raise RuntimeError('CRC mismatch')
                    samples[name].append(rates)
                    print(bus, name, rates, link.read_text().strip(), 'CRC OK', flush=True)
            for name, rows in samples.items():
                print(bus, name, 'median H2D D2H GiB/s', *map(median, zip(*rows)))
        finally:
            call('cuMemFreeHost', pin)
    finally:
        call('cuCtxDestroy_v2', context)


if __name__ == '__main__':
    guard()
    call('cuInit', 0)
    for address in ('0000:01:00.0', '0000:02:00.0'):
        bench(address)
