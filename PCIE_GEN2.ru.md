# PCIe Gen2 на CMP 50HX после перехода Ubuntu на UEFI

Дата проверки: 2027-01-02. Стенд: PVE, VM 1003 `ubuntu-llm`, две NVIDIA CMP 50HX (TU102), гостевая Ubuntu с UEFI OVMF, Secure Boot выключен.

## Итог

Обе карты автоматически выходят на **Gen2** при каждом запуске/перезагрузке гостя:

| Устройство | Guest BDF | Host BDF | Host root port | Режим |
|---|---|---|---|---|
| GPU 0 | `0000:01:00.0` | `05:00.0` | `00:03.0` | Gen2 x16, 5 GT/s |
| GPU 1 | `0000:02:00.0` | `01:00.0` | `00:01.0` | Gen2 x8, 5 GT/s |

`nvidia-smi` в госте:

```text
index, name, pci.bus_id, pcie.link.gen.current, pcie.link.gen.max, pcie.link.width.current
0, NVIDIA CMP 50HX, 00000000:01:00.0, 2, 2, 16
1, NVIDIA CMP 50HX, 00000000:02:00.0, 2, 2, 8
```

Хост:

```text
00:01.0 LnkSta: Speed 5GT/s, Width x8      Target Link Speed: 5GT/s
00:03.0 LnkSta: Speed 5GT/s, Width x16     Target Link Speed: 5GT/s
01:00.0 LnkSta: Speed 5GT/s, Width x8
05:00.0 LnkSta: Speed 5GT/s, Width x16
```

Вычислительный анлок драйвера при этом сохранён: в dmesg обе карты проходят `ADOPT_PASS`.

## Что сделано

### 1. Хост: цель физического root port — Gen2

Оба физических root-порта (`00:01.0` x8 и `00:03.0` x16) поддерживают только `2.5-5 GT/s` (`LnkCap 5GT/s`, `LnkCap2=0x06`). Без `Target Link Speed = Gen2` на физическом root-порте гость не может поднять линию выше Gen1.

Обновлён хук Proxmox `/mnt/pve/samsung_dir/snippets/cmp-link.py`:

- для GPU, привязанной к `vfio-pci`, с Gen3-возможностями на Gen2-only root-порту проверяет стабильность линка и capability;
- если цель root-порта не Gen2, выставляет `CAP_EXP+30.w = 0002` (Target Link Speed Gen2) до старта VM;
- если root уже на Gen2, ничего не меняет;
- физическое переобучение оставляет гостевому драйверу/RM, т.к. до запуска VM обе стороны ещё в Gen1.

Копия хука в репозитории: `cmp-link.py`.

### 2. Гость: ожидание драйвера и P8, затем RM SET_PCIE_SPEED(2)

Добавлен скрипт `cmp50hx-gen2-train` (в госте `/usr/local/sbin/cmp50hx-gen2-train`) и unit `cmp50hx-gen2.service`.

Последовательность:

1. ждёт загрузки NVIDIA-драйвера и появления **всех** CMP 50HX в `nvidia-smi -L` (до 180 с);
2. запускает `cmp-idle-governor.service` и ждёт, пока все GPU перейдут в `P8` (до 90 с);
3. для каждого BDF (`0000:01:00.0`, `0000:02:00.0`) вызывает `cmp50hx-rm-pcie --bdf <bdf> --speed 2` (до 3 попыток);
4. проверяет, что GPU и upstream-порт находятся минимум на `5.0 GT/s` и ширина > 0;
5. при успехе пишет `PASS_GEN2_TRAINED`.

Именно RM `SET_PCIE_SPEED(2)` переобучает физическую линию; переобучение только виртуального root-порта гостя (`00:1c.x`) не меняет физическое состояние.

Unit:

```ini
[Unit]
Description=CMP 50HX PCIe Gen2 training (wait for driver+P8, RM SET_PCIE_SPEED=2)
After=systemd-modules-load.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/cmp50hx-gen2-train
TimeoutStartSec=10min

[Install]
WantedBy=multi-user.target
```

`cmp50hx-gen3.service` отключён. UEFI-пейлоад `50HXUNLK.EFI` удалён из ESP и `BootOrder`: на этой multi-GPU VM он попадал только в `02:00.0` и ломал инициализацию GPU1 (`PRE_RESET_PLM_MISMATCH`, `POST_FWSEC_COMMIT_FAIL`, GSP boot failure). Для Gen2 он не нужен.

## Проверки

### Автоматическая загрузка после `systemctl reboot`

После перезагрузки гостя:

```text
11:55:51 cmp50hx-gen2-train: driver ready: 2 CMP 50HX: 0000:01:00.0 0000:02:00.0
11:56:18 cmp50hx-gen2-train: all GPUs are in P8
11:56:22 cmp50hx-gen2-train: 0000:01:00.0: RM SET_PCIE_SPEED(2), attempt 1
11:56:22 cmp50hx-gen2-train: link 0000:01:00.0: 5.0 GT/s PCIe
11:56:22 cmp50hx-gen2-train: 0000:02:00.0: RM SET_PCIE_SPEED(2), attempt 1
11:56:22 cmp50hx-gen2-train: link 0000:02:00.0: 5.0 GT/s PCIe
11:56:22 cmp50hx-gen2-train: PASS_GEN2_TRAINED: all 2 CMP 50HX cards at Gen2
```

### Полный холодный цикл VM (`qm shutdown 1003` / `qm start 1003`)

После остановки и старта VM хук хоста отработал:

```text
cmp-link: 0000:05:00.0 guest-managed CMP link, root already Gen2
cmp-link: 0000:01:00.0 guest-managed CMP link, root already Gen2
```

После загрузки гостя:

```text
11:58:25 cmp50hx-gen2-train: PASS_GEN2_TRAINED: all 2 CMP 50HX cards at Gen2
nvidia-smi: 01:00.0 Gen2 x16; 02:00.0 Gen2 x8
host lspci: 00:01.0 / 00:03.0 / 01:00.0 / 05:00.0 — Speed 5GT/s
```

### Офлайн-тесты хука

Добавлен `tests/test_cmp_link.py` (10 тестов):

```bash
python3 -m unittest discover -s tests -v
```

Покрыто:

- `decision()`: Gen2, candidate, Gen1-only, нестабильный линк/несовпадение ширины;
- ветка Gen3-capable GPU на Gen2-only root: выставляется только root TLS Gen2, GPU не трогается;
- повторный запуск при уже установленной Gen2-цели: запись не выполняется;
- отказ при нестабильном линке;
- пропуск GPU с не-VFIO драйвером;
- root без поддержки Gen2 не изменяется;
- старая candidate-ветка по-прежнему выставляет только цель root-порта без преждевременного retrain.

Результат: `Ran 10 tests ... OK`.

### Пропускная способность

Простой замер CUDA H2D/D2H (`bench-link.py`, 16 МиБ, 64 повтора, 4 раунда, CRC OK) на Gen2:

| GPU | BDF | Линк | pinned H2D | pinned D2H |
|---|---|---|---|---|
| 0 | `01:00.0` | Gen2 x16 | 5.66 GiB/s (6.08 GB/s) | 6.17 GiB/s (6.62 GB/s) |
| 1 | `02:00.0` | Gen2 x8 | 2.90 GiB/s (3.12 GB/s) | 3.11 GiB/s (3.34 GB/s) |

Подробности и pageable-результаты — в [PCIE_SPEED.ru.md](PCIE_SPEED.ru.md). Это 74–83 % теоретического предела Gen2 (8 GB/s для x16, 4 GB/s для x8), то есть линия работает штатно.

### Ограничение

Текущий максимум без изменения BIOS хоста — **Gen2**. Root-порта физически Gen2-only; для Gen3 нужны IIO-настройки Gen3 в BIOS HUANANZHI X10X99-16D и перезагрузка хоста (требует отдельного окна обслуживания). Ширина x8 у слота `00:01.0` физическая и BIOS её не увеличит.

## Какие попытки были до этого (история репозитория)

По `git log` и README:

1. `0d4c697` … `4492b50` — исследование сбросов PCI/FLR и ReBAR: после FLR/secondary bus reset ReBAR Control падал с 16 GiB к 256 MiB; это диагностика восстановления BAR, а не решение Gen2.
2. `afb82c5` — первый `cmp-link.py`: до старта VM однократный retrain для непривязанных GPU, если обе стороны заявляют Gen2. На оборудовании обе линии остались Gen1.
3. `72598e9` — замеры `bench-link.py`; из 13 полных загрузок двух карт в 9 Gen2-capability сохранялась, но retrain не удался, в 4 capability пропадала между post-booter и gsp-ready. Физически обе линии были Gen1.
4. `fd55d9a` — для VFIO-bound GPU хук стал выставлять только цель Gen2 на физическом root-порте до старта VM; добавлен `observe-link.py`. Наблюдение показало: цель на GPU0 дала `ADOPT_PASS` только на ней, цель на обеих — два `ADOPT_PASS`, но физические линии всё равно Gen1.
5. `d8358bc` — проверка в D0 до старта VM: принудительное переобучение с целями 5 GT/s на обоих концах оставило статус GPU `0x1101` (x16) и `0x1081` (x8); Extended Sync не помог, временные настройки возвращены.

В ходе этой сессии до итогового решения также проверялись и отклонены:

- UEFI-пейлоад `50HXUNLK.EFI` — небезопасен для двух GPU в одной VM, удалён;
- Gen3-тренировка через гостевой policy helper — на Gen2-only root-портах бесполезна;
- ранний запуск Gen2-скрипта без ожидания драйвера/P8 и retrain только виртуального root-порта — не менял физическую линию.

Итоговое отличие: физический root-порт заранее получает цель Gen2, а гость **после готовности драйвера и P8** выполняет RM `SET_PCIE_SPEED(2)` на каждой карте.
