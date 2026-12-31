# Эксплуатация и восстановление

Debian 1003: 10.1.0.132, 120 ГиБ RAM, 16 vCPU, системный диск 64 ГиБ, `/srv/strata` 160 ГиБ (serial STRATA1003A, не ориентируйтесь на букву диска). Две карты по 140 Вт, профиль paired, 32K, общий слот. Монитор http://10.1.0.132/ без авторизации, чат :8080, поиск :8888. Доступ ограничивать на маршрутизаторе. API на 127.0.0.1:11450, управление на 127.0.0.1:11451 (туннель `ssh -N -L 11451:127.0.0.1:11451 user@10.1.0.132`).

## Восстановление на месте

Из проверенной копии этого репозитория в Debian выполните `sudo bash redeploy.sh`. Локальная копия: `sudo bash /root/context-y8juw_7w/deploy/redeploy.sh`. Нужны существующие система, SSH, пользователь strata, смонтированный диск, рабочий движок и веса, драйверы и охлаждение. При недоступной работающей панели сначала проверьте отсутствие запросов и остановите её `sudo systemctl stop strata-panel`. Скрипт сохраняет файлы в `/root/strata-rollback-*`, обновляет панель, монитор, профиль и правила SSH туннеля, перезапускает службы и проверяет обе карты. Не переустанавливает систему, контейнеры, драйверы, веса или клиентские ключи. Для отката восстановите нужные файлы по их относительным путям из выведенного каталога, затем `systemctl daemon-reload` и `systemctl restart strata-panel strata-monitor`. Проверка: `curl -fsS http://10.1.0.132/status`, `systemctl is-active gpu-quiet cmp50-power-limit`, `docker ps`.

## Если потеряна VM

На хосте резервный каталог `/mnt/pve/samsung_dir/recovery-Q4yrFqPl/`: конфигурация VM, PCI mapping, hook, архив настроек и отдельный `deploy.tgz` с актуальными правилами SSH и открытыми ключами. Храните каталог закрытым, скопируйте на независимый носитель. Для нового архива: `vzdump 1003 --mode snapshot --compress zstd --dumpdir /путь/с/запасом`. Не используйте незавершённый архив. Проверка и восстановление только под свободным ID, без автозапуска:

```bash
set -o pipefail
zstd -dc "$ARCHIVE" | vma verify -
# Только если проверка успешна; заранее проверить место и свободный ID
qmrestore "$ARCHIVE" 1099 --storage adata_nwme --unique 1
qm config 1099
```

Не запускайте клон с теми же GPU и IP одновременно с оригиналом. Для проверки дисков используйте изолированный клон без сети, hook и hostpci. Для возврата рабочего стенда нужен ID 1003, штатные mapping и hook `samsung_dir:snippets/cmp-link.py`. Не перезаписывайте живую VM; сначала сохраните её и проверьте архив. После восстановления более раннего образа повторите redeploy и добавьте ключи клиентов. Перед холодным стартом сверяйте BAR и проброс по основной документации. Полное восстановление на отдельном хосте не проверялось.

## Новый клиент Linux

Нужны OpenCode V2, Python 3, SSH и каталог `opencode/` из репозитория. Доступ к приватному репозиторию клиенту не обязателен: передайте только этот каталог по SSH. Не передавайте закрытые ключи. На клиенте выполните `ssh-keygen -t ed25519 -f ~/.ssh/strata` (не заменяйте существующий ключ). Для службы без ввода пароля нужен отдельный ключ без passphrase. Передайте только `strata.pub` администратору Debian. На Debian от root после проверки открытого ключа:

```bash
ssh-keygen -lf /tmp/strata.pub
printf 'restrict,port-forwarding,permitopen="127.0.0.1:11450",command="/bin/false" %s\n' "$(cat /tmp/strata.pub)" >> /home/strata-tunnel/.ssh/authorized_keys
chown strata-tunnel:strata-tunnel /home/strata-tunnel/.ssh/authorized_keys
chmod 600 /home/strata-tunnel/.ssh/authorized_keys
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

На клиенте сравните отпечаток сервера с напечатанным выше при первом подключении. Закройте ручной туннель Ctrl+C перед установкой службы. Если порт занят локальным сервером, не запускайте второй туннель. Из корня репозитория:

```bash
ssh -NT -i ~/.ssh/strata -L 127.0.0.1:11450:127.0.0.1:11450 strata-tunnel@10.1.0.132
mkdir -p ~/.config/systemd/user
install -m644 opencode/strata-tunnel.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now strata-tunnel
curl -fsS http://127.0.0.1:11450/health
python3 opencode/connect.py
mkdir -p ~/projects/demo
cd ~/projects/demo
opencode run 'Ответь только LAN_OK' </dev/null
```

`connect.py` сохраняет старый JSON, меняет локального провайдера, выбор по умолчанию и роли architect/reviewer. JSONC объединяйте вручную. После смены серверного профиля повторите подключение. Для отзыва удалите строку соответствующего ключа на Debian и завершите туннель. Для автозапуска до входа: `sudo loginctl enable-linger "$USER"`. Агент выполняет команды на клиенте, не на сервере. См. [примеры](opencode/README.md).

Тестовая Ubuntu 1008: 2 ядра, 4 ГиБ RAM, 16 ГиБ диск, DHCP (при проверке 10.1.0.151), автозапуск VM выключен. На Proxmox `ssh -i /root/.ssh/strata-test-1008 ubuntu@10.1.0.151`, затем `cd ~/projects/demo` и `opencode`. Копия клиентских скриптов в `~/setup/`. После перезапуска подтверждены автоматический туннель и ответ RESTORE_OK. При смене адреса смотрите аренду DHCP. Не публикуйте приватные ключи.
