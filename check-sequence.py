import re, sys
from pathlib import Path
text=Path(sys.argv[1]).read_text()
a,b=map(int,re.search(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)',text).groups())
if a!=b: raise SystemExit('Trace lost events')
_,stop,start,_=re.split('tracing_mark_write: (?:shutdown 1003|start 1003|qm start returned)',text)
print('Shutdown FLR:',stop.count('pcie_flr <-'))
expected=['pci_reset_function']*2+['vfio_pci_core_enable']*2+['vfio_pci_core_ioctl']*2
result=[]
source=None
for line in start.splitlines():
    if 'pci_try_reset_function <-' in line: source=line.split('<-')[-1].strip()
    if 'pci_reset_function <-' in line: source='pci_reset_function'
    if 'pcie_flr <-' in line:
        result.append(source);source=None
print('Startup FLR callers:',result)
print('pci_dev_restore:',start.count('pci_dev_restore <-'))
if result!=expected or start.count('pci_dev_restore <-')!=6 or 'pci_bridge_secondary_bus_reset <-' in start:
    raise SystemExit('Unexpected reset sequence; review raw trace')
print('Observed sequence matches baseline; no BDF attribution or hardware state inferred')
