#!/usr/bin/python3 -I
"""VM 1003 only. Standard PCIe retrain, never change vendor registers."""
import sys, time, subprocess as sp, syslog
from pathlib import Path

PAIRS = [('05','03',16,88),('01','01',8,85)]
BASE = Path('/sys/bus/pci/devices')
TLS, STATUS = 'CAP_EXP+30.w','CAP_EXP+12.w'

def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def log(line):
    print(line, flush=True)
    syslog.syslog(syslog.LOG_NOTICE,line)

def pci(dev, *args):
    text = sp.check_output(['setpci','-s',dev.name,*args],text=True,timeout=3)
    return [int(n,16) for n in text.split()]

def decision(width, sides):
    for cap, vec, status, target in sides:
        require((status>>4)&63 == width and not status&0x800 and status&15 in (1,2), 'link unstable')
        require(cap&15 in (1,2) and vec in (2,6) and target&15 in (1,2), 'unknown capabilities')
    require(sides[0][2]&15 == sides[1][2]&15,'link disagreement')
    if sides[0][2]&15 == 2:
        return 'Gen2'
    if any(cap&15<2 or not vec&4 for cap,vec,_,_ in sides):
        return 'Gen1-only'
    return 'candidate'

def inspect(pair):
    bus, port, width, group = pair
    gpu = BASE/('0000:'+bus+':00.0'); root = BASE/('0000:00:'+port+'.0')
    require(gpu.resolve().parent == root.resolve() and list(root.glob('0000:??:??.?')) == [root/gpu.name], 'topology')
    require((gpu/'iommu_group').resolve().name==str(group) and len(list((gpu/'iommu_group/devices').iterdir()))==1,'group')
    require(not int((gpu/'enable').read_text()) and not (gpu/'driver').is_symlink(), 'device bound or enabled')
    require(pci(gpu,'0.l','2c.l')==[0x1e0910de,0x155410de] and not pci(gpu,'COMMAND')[0]&4,'identity or DMA')
    require(not (BASE/gpu.name/'driver').is_symlink() and sp.run(['fuser',str(gpu/'resource0')],timeout=3).returncode==1,'in use')
    require(pci(gpu,'CAP_PM+4.w')[0]&3 == 0, 'not D0')
    sides=[pci(d,'CAP_EXP+0c.l','CAP_EXP+2c.l',STATUS,TLS) for d in (gpu,root)]
    return gpu,root,sides,decision(width,sides)

def prepare_bound(pair):
    bus, port, width, group = pair
    gpu = BASE/('0000:'+bus+':00.0')
    root = BASE/('0000:00:'+port+'.0')
    if (gpu/'driver').resolve().name != 'vfio-pci':
        log(gpu.name+' skip non-VFIO driver')
        return
    require(gpu.resolve().parent == root.resolve() and list(root.glob('0000:??:??.?')) == [root/gpu.name], 'topology')
    require((gpu/'iommu_group').resolve().name == str(group) and len(list((gpu/'iommu_group/devices').iterdir())) == 1, 'group')
    require(pci(gpu,'0.l','2c.l') == [0x1e0910de,0x155410de], 'identity')
    sides = [pci(d,'CAP_EXP+0c.l','CAP_EXP+2c.l',STATUS,TLS) for d in (gpu,root)]
    if sides[0][1] & 0x0e == 0x0e and sides[1][1] == 0x06:
        # Gen3-capable GPU on a Gen2-only root port: keep the physical root port
        # target at Gen2; the guest CMP driver performs the actual retrain.
        for cap, _, status, target in sides:
            require(cap & 15 in (2, 3) and target & 15 in (1, 2, 3), 'unknown capabilities')
            require((status >> 4) & 63 == width and not status & 0x800 and status & 15 in (1, 2, 3), 'link unstable')
        require(sides[0][2] & 15 == sides[1][2] & 15, 'link disagreement')
        if sides[1][3] & 15 != 2:
            require(not int((gpu/'enable').read_text()) and not pci(gpu,'COMMAND')[0]&4, 'enabled or DMA')
            require(not Path('/run/qemu-server/1003.pid').exists(), 'VM active')
            pci(root, TLS+'=0002:000f')
            require(pci(root,TLS)[0]&15 == 2, 'root target rejected')
            log(f'{gpu.name} root target set to Gen2 for guest retrain')
        else:
            log(f'{gpu.name} guest-managed CMP link, root already Gen2')
        return
    mode = decision(width,sides)
    if sides[1][3]&15 == 2:
        log(f'{gpu.name} {mode}, root target Gen2, no change')
        return
    if sides[1][0]&15 != 2 or not sides[1][1]&4:
        log(f'{gpu.name} {mode}, root lacks Gen2, no change')
        return
    node = Path('/dev/vfio')/str(group)
    require(node.exists() and sp.run(['fuser',str(node)],timeout=3).returncode == 1, 'VFIO busy')
    require(not int((gpu/'enable').read_text()) and not pci(gpu,'COMMAND')[0]&4, 'enabled or DMA')
    require(not pci(root,'CAP_EXP+10.w')[0]&0x30 and not Path('/run/qemu-server/1003.pid').exists(), 'port or VM active')
    pci(root,TLS+'=0002:000f')
    require(pci(root,TLS)[0]&15 == 2, 'root target rejected')
    log(gpu.name+' physical root target Gen2 only, no retrain')


def main():
    syslog.openlog('cmp-link')
    require(not Path('/run/qemu-server/1003.pid').exists(),'VM pid present')
    for pair in PAIRS:
        gpu=BASE/('0000:'+pair[0]+':00.0')
        if (gpu/'driver').is_symlink():
            prepare_bound(pair)
            continue
        gpu,root,sides,mode=inspect(pair)
        log(f'{gpu.name} {mode} x{pair[2]}')
        if mode!='candidate':
            continue
        require(not pci(root,'CAP_EXP+10.w')[0]&0x30,'port disabled or training')
        require(inspect(pair)[2]==sides,'state changed')
        try:
            for dev in (gpu,root):
                pci(dev,TLS+'=0002:000f')
                require(pci(dev,TLS)[0]&15==2,'target rejected')
            pci(root,'CAP_EXP+10.w=0020:0020')
            time.sleep(.15)
            for _ in range(20):
                if not pci(root,STATUS)[0]&0x800:
                    break
                time.sleep(.05)
            result=inspect(pair)[3]
            log(gpu.name+' after retrain: '+('Gen2' if result=='Gen2' else 'Gen1'))
            if result=='Gen2':
                continue
        except Exception:
            log(gpu.name+' inspection required, abort startup')
            raise
        for dev,side in zip((gpu,root),sides):
            pci(dev,TLS+'=%04x:000f'%(side[3]&15))
            require(pci(dev,TLS)[0]==side[3],'target rollback failed')

if __name__=='__main__' and sys.argv[1:]==['1003','pre-start']:
    main()
