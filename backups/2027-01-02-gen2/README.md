# Snapshot of the working PCIe Gen2 setup (2027-01-02)

Backups made before attempting further link-speed changes:

- PVE host directory: `/root/cmp50hx-gen2-backup-20270102T120750Z/`
- PVE host archive: `/root/cmp50hx-gen2-backup-20270102T120750Z.tar.gz` (+ `.sha256`)
- Guest directory: `/opt/cmp50hx-unlock/backups/gen2-20270102T120750Z/`
- Guest archive: `/opt/cmp50hx-unlock/backups/gen2-20270102T120750Z.tar.gz` (copied on host into `guest/`)

This directory is a readable copy of the same files in git.

## Restore host (VM 1003 must be stopped)

```bash
install -m 0700 host/cmp-link.py /mnt/pve/samsung_dir/snippets/cmp-link.py
install -o root -g www-data -m 0640 host/1003.conf /etc/pve/qemu-server/1003.conf
install -o root -g www-data -m 0640 host/pci.cfg /etc/pve/mapping/pci.cfg
```

The hook runs at the next VM start. Check `sha256sum -c SHA256SUMS` first.

## Restore guest (Ubuntu VM)

```bash
sudo install -m 0755 guest/sbin/cmp50hx-* /usr/local/sbin/
sudo install -m 0644 guest/systemd/*.service /etc/systemd/system/
sudo install -m 0644 guest/modprobe.d/*.conf /etc/modprobe.d/
sudo systemctl daemon-reload
sudo systemctl enable cmp-idle-governor.service cmp50hx-gen2.service
sudo systemctl disable cmp50hx-gen3.service
sudo reboot
```

`guest/state.txt` records the enabled services and link state at backup time.
