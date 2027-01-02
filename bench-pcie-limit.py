"""Measure best-case PCIe bandwidth on CMP 50HX: large pinned buffers, sync and async CUDA copies."""
import ctypes as c
from pathlib import Path
from time import perf_counter

cuda = c.CDLL('libcuda.so.1')
SIZE = 256 << 20
ITERS = 16  # 4 GiB per direction per test


def call(name, *args):
    rc = getattr(cuda, name)(*args)
    if rc:
        raise RuntimeError(name, rc)


def rate(nbytes, start):
    return nbytes / (perf_counter() - start) / (1 << 30)


def bench(bus):
    device, context = c.c_int(), c.c_void_p()
    call('cuDeviceGetByPCIBusId', c.byref(device), bus.encode())
    call('cuCtxCreate_v2', c.byref(context), 0, device)
    gpu_a, gpu_b = c.c_uint64(), c.c_uint64()
    host_a, host_b = c.c_void_p(), c.c_void_p()
    stream_a, stream_b = c.c_void_p(), c.c_void_p()
    try:
        call('cuMemAlloc_v2', c.byref(gpu_a), c.c_size_t(SIZE))
        call('cuMemAlloc_v2', c.byref(gpu_b), c.c_size_t(SIZE))
        call('cuMemAllocHost_v2', c.byref(host_a), c.c_size_t(SIZE))
        call('cuMemAllocHost_v2', c.byref(host_b), c.c_size_t(SIZE))
        call('cuStreamCreate', c.byref(stream_a), 0)
        call('cuStreamCreate', c.byref(stream_b), 0)
        c.memset(host_a, 0x5a, SIZE)
        c.memset(host_b, 0xa5, SIZE)
        total = SIZE * ITERS

        for label, fn_h2d, fn_d2h, stream in (
            ('sync', 'cuMemcpyHtoD_v2', 'cuMemcpyDtoH_v2', None),
            ('async', 'cuMemcpyHtoDAsync_v2', 'cuMemcpyDtoHAsync_v2', stream_a),
        ):
            # H2D
            start = perf_counter()
            for _ in range(ITERS):
                if stream is None:
                    call(fn_h2d, gpu_a, host_a, c.c_size_t(SIZE))
                else:
                    call(fn_h2d, gpu_a, host_a, c.c_size_t(SIZE), stream)
            if stream is not None:
                call('cuStreamSynchronize', stream)
            h2d = total / (perf_counter() - start) / (1 << 30)
            # D2H
            c.memset(host_b, 0, SIZE)
            start = perf_counter()
            for _ in range(ITERS):
                if stream is None:
                    call(fn_d2h, host_b, gpu_a, c.c_size_t(SIZE))
                else:
                    call(fn_d2h, host_b, gpu_a, c.c_size_t(SIZE), stream)
            if stream is not None:
                call('cuStreamSynchronize', stream)
            d2h = total / (perf_counter() - start) / (1 << 30)
            ok = c.string_at(host_b, 16) == b'\x5a' * 16
            print(f'{bus} {label:5s} {SIZE >> 20}MiB x {ITERS}: H2D {h2d:.3f} GiB/s D2H {d2h:.3f} GiB/s CRC={"OK" if ok else "FAIL"}', flush=True)

        # Concurrent full-duplex H2D and D2H on separate buffers/streams.
        c.memset(host_b, 0, SIZE)
        start = perf_counter()
        for _ in range(ITERS):
            call('cuMemcpyHtoDAsync_v2', gpu_a, host_a, c.c_size_t(SIZE), stream_a)
            call('cuMemcpyDtoHAsync_v2', host_b, gpu_b, c.c_size_t(SIZE), stream_b)
        call('cuStreamSynchronize', stream_a)
        call('cuStreamSynchronize', stream_b)
        elapsed = perf_counter() - start
        both = total / elapsed / (1 << 30)
        print(f'{bus} duplex {SIZE >> 20}MiB x {ITERS}: {both:.3f} GiB/s per direction (aggregate {both * 2:.3f} GiB/s) elapsed {elapsed:.2f}s', flush=True)
    finally:
        call('cuCtxDestroy_v2', context)


if __name__ == '__main__':
    call('cuInit', 0)
    for address in ('0000:01:00.0', '0000:02:00.0'):
        bench(address)
