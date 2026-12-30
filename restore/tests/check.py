import ctypes, pathlib, subprocess
base = pathlib.Path(__file__).resolve().parent
sim = ctypes.CDLL(str(base / 'sim.so')).simulate
cases = [3+20, 2, 0, 0, 0, 4+20, 4+10, 0, 3+20, 4+20]
for i, expected in enumerate(cases):
    for arm, commit, want in [(1,1,expected), (0,1,0), (1,0,2 if i==1 else 0 if i in (2,3,4,7) else 1)]:
        got = sim(i, arm, commit)
        if got != want: raise SystemExit((i, arm, commit, got, want))
print('30 simulated transitions passed')
ko = str(base.parent / 'cmp50_restore.ko')
ver = subprocess.check_output(['modinfo','-F','vermagic',ko],text=True)
if ver.split()[0] != '6.8.4-2-pve': raise SystemExit(ver)
imports = subprocess.check_output(['nm','-u',ko],text=True)
for forbidden in ('pci_write_config','pci_reset','pci_set_master','pci_resize_resource','vfio_'):
    if forbidden in imports: raise SystemExit(forbidden)
print('vermagic and import checks passed')
