#!/usr/bin/python3
import argparse, pathlib, subprocess, tempfile, os, time, signal
from contextlib import contextmanager
P=pathlib.Path
base=P(__file__).resolve().parent
root=P('/sys/kernel/tracing')
functions='pci_reset_function pci_try_reset_function __pci_reset_function_locked pci_reset_function_locked pci_dev_restore pci_restore_state pcie_flr pci_bridge_secondary_bus_reset vfio_pci_core_enable vfio_pci_core_finish_enable vfio_pci_core_disable vfio_pci_core_close_device vfio_pci_dev_set_hot_reset vfio_pci_open_device'.split()
@contextmanager
def trace(out):
    available={x.split()[0] for x in (root/'available_filter_functions').read_text().splitlines() if x.strip()}
    missing=set(functions)-available
    if missing: raise RuntimeError(missing)
    path=root/'instances'/('cmp50-'+str(os.getpid()))
    path.mkdir()
    try:
        (path/'tracing_on').write_text('0')
        (path/'buffer_size_kb').write_text('64')
        (path/'set_ftrace_filter').write_text('\n'.join(functions)+'\n')
        actual=(path/'set_ftrace_filter').read_text()
        (out/'filter').write_text(actual)
        if {l.split()[0] for l in actual.splitlines() if l.strip()}!=set(functions): raise RuntimeError('filter mismatch')
        (path/'current_tracer').write_text('function')
        (path/'tracing_on').write_text('1')
        yield path
    finally:
        try:
            (path/'tracing_on').write_text('0')
            (out/'trace').write_text((path/'trace').read_text())
        finally:
            try: (path/'current_tracer').write_text('nop')
            finally: path.rmdir()

def snapshot(out,stage):
    text=subprocess.check_output(['lspci','-Dvvk','-d','10de:1e09'],text=True)
    (out/stage).write_text(text)
    print('\n'.join(l for l in text.splitlines() if 'BAR 1:' in l or 'Region 1:' in l))

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--observe',action='store_true',help='Observe for up to 120 seconds. Does not stop or start VM.')
    opt=args.parse_args()
    signal.signal(signal.SIGTERM,lambda *_:exit(143))
    os.umask(0o077)
    out=P(tempfile.mkdtemp(prefix='trace-',dir=base));print(out,flush=True)
    snapshot(out,'before')
    with trace(out) as inst:
        (inst/'trace_marker').write_text('cmp50 begin')
        if opt.observe:
            print('Recording; Ctrl+C to finish',flush=True)
            try: time.sleep(120)
            except KeyboardInterrupt: pass
        (inst/'trace_marker').write_text('cmp50 end')
    snapshot(out,'after')
    text=(out/'trace').read_text()
    if 'cmp50 begin' not in text or 'cmp50 end' not in text: raise RuntimeError('trace incomplete')
    print('markers OK; function events:',sum(' <-' in l for l in text.splitlines()))
