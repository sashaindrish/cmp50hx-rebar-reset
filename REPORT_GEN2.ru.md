# Отчёт: PCIe Gen2 для двух CMP 50HX в VM 1003

Дата: 2027-01-02. Стенд: PVE-хост HUANANZHI X10X99-16D (AMI BIOS 5.11, Xeon E5-2690 v4), VM 1003 `ubuntu-llm`, две NVIDIA CMP 50HX (TU102), гостевая Ubuntu с UEFI OVMF, Secure Boot выключен.

## 1. Итог

Обе карты автоматически выходят на **PCIe Gen2 (5 GT/s)** при загрузке и перезагрузке гостя, вычислительный анлок сохранён. На Gen2 достигнут практический предел пропускной способности.

### 1.1. Линии и устройства

| GPU | Host BDF | Host root port | Guest BDF | Линк | Target Link Speed | Пропускная способность H2D / D2H (pinned, max) |
|---|---|---|---|---|---|---|
| 0 | `0000:05:00.0` | `0000:00:03.0` (x16) | `0000:01:00.0` | Gen2 x16, 5 GT/s | Gen2 (5 GT/s) | 6.22 / 6.66 GB/s (78–83 % от 8 GB/s) |
| 1 | `0000:01:00.0` | `0000:00:01.0` (x8) | `0000:02:00.0` | Gen2 x8, 5 GT/s | Gen2 (5 GT/s) | 3.18 / 3.35 GB/s (80–84 % от 4 GB/s) |

```text
nvidia-smi (guest):
0, NVIDIA CMP 50HX, 00000000:01:00.0, gen=2, width=16
1, NVIDIA CMP 50HX, 00000000:02:00.0, gen=2, width=8

lspci (host):
00:03.0 LnkSta: Speed 5GT/s, Width x16   Target Link Speed: 5GT/s
05:00.0 LnkSta: Speed 5GT/s, Width x16
00:01.0 LnkSta: Speed 5GT/s, Width x8    Target Link Speed: 5GT/s
01:00.0 LnkSta: Speed 5GT/s, Width x8
```

## 2. Топология

```text
                         PVE host (Xeon E5-2690 v4, AMI BIOS 5.11)
                         =========================================
  root port 00:03.0 (Gen2 x16)                    root port 00:01.0 (Gen2 x8)
        |                                                |
        +--> host 05:00.0 [VFIO group 88]                 +--> host 01:00.0 [VFIO group 85]
        |         |                                               |
        |         | hostpci0: mapping=nvidia_cmp50hx_2             | hostpci1: mapping=nvidia_cmp50hx_1
        |         v                                               v
        |    guest 01:00.0  --- GPU 0 (NVIDIA CMP 50HX)       guest 02:00.0 --- GPU 1 (NVIDIA CMP 50HX)
        |         Gen2 x16, 5 GT/s                               Gen2 x8, 5 GT/s
        |         6.22 / 6.66 GB/s H2D / D2H                    3.18 / 3.35 GB/s H2D / D2H
        |                                               |
        +-------- оба GPU доступны в одной VM ----------+
                 VM 1003 ubuntu-llm, UEFI OVMF
                 hookscript: samsung_dir:snippets/cmp-link.py
```

## 3. Что сделано

### 3.1. Хост: хук Proxmox `cmp-link.py`

Файл: `/mnt/pve/samsung_dir/snippets/cmp-link.py` (копия в репозитории: `cmp-link.py`).

- проверяет, что GPU привязана к `vfio-pci`, топологию, IOMMU-группу и идентификаторы `10de:1e09` / `10de:1554`;
- читает capability и статус линка GPU и физического root-порта;
- для Gen3-способной GPU на Gen2-only root-порте проверяет стабильность линка;
- если `Target Link Speed` root-порта не Gen2 — выставляет `CAP_EXP+30.w = 0002` (Gen2) до запуска VM;
- если цель уже Gen2 — ничего не пишет (`guest-managed CMP link, root already Gen2`);
- физическое переобучение оставляет гостевому драйверу/RM.

Резервная копия прежнего хука на хосте: `/mnt/pve/samsung_dir/snippets/cmp-link.py.bak.20270102144820`.

### 3.2. Гость: `cmp50hx-gen2-train` и `cmp50hx-gen2.service`

Установлены:

- `/usr/local/sbin/cmp50hx-gen2-train`
- `/etc/systemd/system/cmp50hx-gen2.service` (enabled)
- `/etc/systemd/system/cmp50hx-gen3.service` (disabled)
- `/etc/systemd/system/cmp-idle-governor.service` (enabled)

Алгоритм `cmp50hx-gen2-train`:

1. ждёт загрузки NVIDIA-драйвера и появления **всех** CMP 50HX в `nvidia-smi -L` (до 180 с);
2. запускает `cmp-idle-governor.service` и ждёт переход всех GPU в `P8` (до 90 с);
3. для каждого BDF (`0000:01:00.0`, `0000:02:00.0`) вызывает `cmp50hx-rm-pcie --bdf <bdf> --speed 2` (до 3 попыток);
4. проверяет, что GPU и upstream-порт на `5.0 GT/s` и ширина > 0;
5. при успехе пишет `PASS_GEN2_TRAINED`.

```text
Боевой цикл запуска
===================

qm start 1003
    |
    v
[PVE hook cmp-link.py]
  проверка VFIO/топологии/IOMMU/identity
  проверка стабильности и capability линка
  root TLS != Gen2 ? --да--> CAP_EXP+30.w = 0002 (Gen2)
        |                           |
        | нет (уже Gen2)            v
        +---------------------------+
                    |
                    v
            QEMU/VFIO стартует VM 1003
                    |
                    v
        Ubuntu guest boot + NVIDIA driver
                    |
                    v
        nvidia-smi -L видит 2 CMP 50HX
                    |
                    v
        cmp-idle-governor -> все GPU в P8
                    |
                    v
        cmp50hx-gen2.service (oneshot)
          для каждого BDF: RM SET_PCIE_SPEED(2)
          попытки до 3; проверка 5.0 GT/s и width > 0
                    |
                    v
        PASS_GEN2_TRAINED: all 2 CMP 50HX cards at Gen2
```

### 3.3. UEFI и драйвер

- `50HXUNLK.EFI` удалён из ESP и `BootOrder`: на multi-GPU VM он попадал только в `02:00.0` и ломал инициализацию GPU1 (`PRE_RESET_PLM_MISMATCH`, `POST_FWSEC_COMMIT_FAIL`, GSP boot failure);
- `cmp50hx-gen3.service` отключён: на Gen2-only root-портах Gen3 недоступен;
- вычислительный анлок драйвера сохранён: в `dmesg` обе карты проходят `ADOPT_PASS`;
- модули драйвера: `/etc/modprobe.d/cmp-unlock.conf` (`blacklist nouveau`) и `/etc/modprobe.d/cmp50hx-unlock.conf` (`cmp50rebar_size=8`, `cmp50_pcie_gen3=1`, `cmp50_preunlocked_handoff=1`, `NVreg_EnablePCIeGen3=1`, `RMPcieLinkSpeed=0x5`).

## 4. Проверки

### 4.1. Автоматическая загрузка гостя

После `systemctl reboot`:

```text
cmp50hx-gen2-train: driver ready: 2 CMP 50HX: 0000:01:00.0 0000:02:00.0
cmp50hx-gen2-train: all GPUs are in P8
cmp50hx-gen2-train: 0000:01:00.0: RM SET_PCIE_SPEED(2), attempt 1
cmp50hx-gen2-train: link 0000:01:00.0: 5.0 GT/s PCIe
cmp50hx-gen2-train: 0000:02:00.0: RM SET_PCIE_SPEED(2), attempt 1
cmp50hx-gen2-train: link 0000:02:00.0: 5.0 GT/s PCIe
cmp50hx-gen2-train: PASS_GEN2_TRAINED: all 2 CMP 50HX cards at Gen2
```

### 4.2. Полный холодный цикл VM

После `qm shutdown 1003` и `qm start 1003` хук хоста отработал:

```text
cmp-link: 0000:05:00.0 guest-managed CMP link, root already Gen2
cmp-link: 0000:01:00.0 guest-managed CMP link, root already Gen2
```

После загрузки гостя — снова `PASS_GEN2_TRAINED`, `nvidia-smi`: `01:00.0` Gen2 x16, `02:00.0` Gen2 x8.

### 4.3. Офлайн-тесты хука

`tests/test_cmp_link.py`, 10 тестов:

- `decision()`: Gen2, candidate, Gen1-only, нестабильный линк/несовпадение ширины;
- Gen3-capable GPU на Gen2-only root: выставляется только root TLS Gen2;
- повторный запуск при уже установленной Gen2-цели: без записи;
- отказ при нестабильном линке;
- пропуск GPU с не-VFIO драйвером;
- root без поддержки Gen2 не изменяется;
- старая candidate-ветка выставляет только цель root-порта.

Результат: `Ran 10 tests ... OK`.

### 4.4. Замеры пропускной способности

Методика: CUDA Driver API, `cuMemcpyHtoD_v2` / `cuMemcpyDtoH_v2` и async-варианты, pinned-буферы, CRC32 после каждого замера. Подробности — в [PCIE_SPEED.ru.md](PCIE_SPEED.ru.md), скрипты — `bench-link.py` и `bench-pcie-limit.py`.

| GPU | Линк | Буфер / режим | H2D | D2H |
|---|---|---|---|---|
| `01:00.0` | Gen2 x16 | 16 МиБ pinned, sync | 5.66 GiB/s (6.08 GB/s) | 6.17 GiB/s (6.62 GB/s) |
| `01:00.0` | Gen2 x16 | 256 МиБ pinned, async | 5.79 GiB/s (6.22 GB/s) | 6.21 GiB/s (6.66 GB/s) |
| `02:00.0` | Gen2 x8 | 16 МиБ pinned, sync | 2.90 GiB/s (3.12 GB/s) | 3.11 GiB/s (3.34 GB/s) |
| `02:00.0` | Gen2 x8 | 256 МиБ pinned, async | 2.96 GiB/s (3.18 GB/s) | 3.12 GiB/s (3.35 GB/s) |

Одновременная двусторонняя передача: x16 — 5.30 GiB/s на направление (10.60 GiB/s суммарно), x8 — 2.65 GiB/s на направление (5.30 GiB/s суммарно).

Вывод: Gen2 работает штатно; 78–84 % теоретического предела — практический максимум из-за 8b/10b и накладных расходов TLP/DLLP при `MaxPayload 256`. Увеличение буфера и async прироста не дали.

## 5. Что было до этого

| Коммит | Что проверялось | Результат |
|---|---|---|
| `0d4c697` … `4492b50` | Сбросы PCI/FLR и ReBAR | После сброса ReBAR падал с 16 GiB к 256 MiB; диагностика BAR, не Gen2 |
| `afb82c5` | Первый `cmp-link.py`, однократный retrain до старта VM | Обе линии остались Gen1 |
| `72598e9` | 13 полных загрузок, `bench-link.py` | Gen2 capability то сохранялась, то пропадала; физически Gen1 |
| `fd55d9a` | Цель Gen2 на root-порте + `observe-link.py` | `ADOPT_PASS` появился, физические линии остались Gen1 |
| `d8358bc` | Принудительный retrain в D0 до старта VM | Статусы GPU `0x1101`/`0x1081`, Extended Sync не помог |
| в этой сессии | `50HXUNLK.EFI`, Gen3-тренировка, ранний retrain виртуального root-порта | Отклонены: ломают multi-GPU, бесполезны на Gen2-only root-портах |

Итоговое отличие: физический root-порт заранее получает цель Gen2, а гость **после загрузки драйвера и перехода GPU в P8** выполняет RM `SET_PCIE_SPEED(2)` на каждой карте.

## 6. Настройки и резервные копии

| Что | Где | Назначение |
|---|---|---|
| Хук PVE | `/mnt/pve/samsung_dir/snippets/cmp-link.py` | цель Gen2 на root-порте до старта VM |
| VM 1003 | `/etc/pve/qemu-server/1003.conf` | `hookscript`, `hostpci0/1`, OVMF, q35 |
| PCI mapping | `/etc/pve/mapping/pci.cfg` | `nvidia_cmp50hx_1/2` |
| Гостевые скрипты | `/usr/local/sbin/cmp50hx-gen2-train`, `cmp50hx-rm-pcie` | ожидание driver+P8, RM training |
| Гостевые unit | `/etc/systemd/system/cmp50hx-gen2.service`, `cmp-idle-governor.service` | автозапуск и P8 |
| Снимок в репозитории | `backups/2027-01-02-gen2/` | копия настроек, `SHA256SUMS`, инструкция восстановления |
| Хост-бэкап | `/root/cmp50hx-gen2-backup-20270102T120750Z/` + `.tar.gz` | конфиги хоста и архив гостя |
| Гостевой бэкап | `/opt/cmp50hx-unlock/backups/gen2-20270102T120750Z/` | скрипты, unit, modprobe, состояние |

## 7. Следующие шаги для роста скорости

| Вариант | Что нужно | Ожидаемый эффект |
|---|---|---|
| Gen3 (8 GT/s) | BIOS: IIO/PCIe порты `00:01.0` и `00:03.0` в Gen3, перезагрузка хоста, затем Gen3-тренировка | до ~2×: x16 ~10–12 GB/s, x8 ~5–6 GB/s |
| x16 для второй карты | Переставить GPU из физического слота x8 в свободный x16 | для GPU 1 до ~6–7 GB/s вместо ~3.3 GB/s |
| Дальнейшая оптимизация Gen2 | — | Практически исчерпано: 78–84 % теоретического предела |
