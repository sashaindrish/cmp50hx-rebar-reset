#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID = 0 && -x /srv/strata/runtime/control/bin/strata ]]
mountpoint -q /srv/strata
id strata >/dev/null
ip -4 addr show | grep -q 'inet 10\.1\.0\.132/'
b=$(mktemp -d /root/strata-rollback-XXXXXXXX)
echo "Backup: $b"
lib=/usr/local/lib/strata-panel
units=/etc/systemd/system
conf=/etc/ssh/sshd_config.d/60-strata-tunnel.conf
for path in "$lib" "$units"/strata-{panel,monitor}.service "$units/strata-panel.service.d" /etc/strata-monitor.conf "$conf" /home/strata-tunnel/.ssh/authorized_keys; do
    if [[ -e $path ]]; then mkdir -p "$b$(dirname "$path")"; cp -a "$path" "$b$path"; fi
done
if systemctl is-active --quiet strata-panel; then
    python3 - <<'PY'
import json,urllib.request
v=json.load(urllib.request.urlopen('http://127.0.0.1:11451/status',timeout=5))
if v['busy'] or (v['ready'] and (v.get('active',1) or v.get('queued',1))):
    raise SystemExit('Busy')
PY
fi
install -d -m755 "$lib" "$units/strata-panel.service.d"
install -m644 panel.{html,py} monitor.{html,py} "$lib/"
install -m644 strata-{panel,monitor}.service "$units/"
printf '[Service]\nEnvironment=STRATA_PROFILE=paired\n' > "$units/strata-panel.service.d/paired.conf"
echo MONITOR_IP=10.1.0.132 > /etc/strata-monitor.conf
if ! id strata-tunnel >/dev/null 2>&1; then useradd -m -s /usr/sbin/nologin strata-tunnel; fi
[[ $(getent passwd strata-tunnel | cut -d: -f6) = /home/strata-tunnel ]]
install -d -m700 -o strata-tunnel -g strata-tunnel /home/strata-tunnel/.ssh
install -m644 opencode/tunnel.conf "$conf"
if ! /usr/sbin/sshd -t; then
    if [[ -f $b$conf ]]; then cp -a "$b$conf" "$conf"; else rm -f "$conf"; fi
    exit 1
fi
systemctl reload ssh
systemctl daemon-reload
systemctl enable strata-panel strata-monitor
systemctl restart strata-panel strata-monitor
python3 - <<'PY'
import json,time,urllib.request
for _ in range(90):
    try:
        v=json.load(urllib.request.urlopen('http://10.1.0.132/status',timeout=3))
        if v['ready'] and len(v['cards'])==2 and all(r[8]==140 for r in v['cards']):
            print('Ready: two GPUs at 140 W');break
    except (OSError, KeyError): pass
    time.sleep(3)
else: raise SystemExit('Check journalctl -u strata-panel -u strata-monitor')
PY
