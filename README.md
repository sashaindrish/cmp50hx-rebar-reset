# cmp50hx-rebar-reset

[Русское описание](README.ru.md)

Experimental Linux PCI reset diagnostics and offline BAR1 restoration prototype for NVIDIA CMP 50HX (TU102). **Not a VFIO driver or a production fix.**

On the test system, FLR and secondary bus reset changed ReBAR Control from 16 GiB to 256 MiB while Linux retained a 16 GiB resource. `observer/` records PCI state around resets. `restore/` tests a single guarded recovery attempt per binding. `trace-reset.py` records kernel function calls via tracefs; `check-sequence.py` analyzes a specifically marked VM 1003 cycle, not arbitrary traces. Function traces do not identify individual devices.

## Status and safety

Target: Linux 6.8.4-2-pve, PCI 10de:1e09, subsystem 10de:1554. Device and upstream port addresses are intentionally restricted to the original test topology. An earlier diagnostic build reached `result=dry-run` on hardware. The first offline hardware write restored CAP `0x7fc00`, but CTRL stayed `0x801` (256 MiB). This is a verification failure, not success. `restore/offline.py` tests a separate Linux sysfs resize on an unbound GPU after module removal. By default it checks preconditions only. Its explicit `--apply-offline` mode can reassign PCI resources and cannot undo a failed operation. Use only under exclusive maintenance with VM 1003 stopped and restart attempts excluded. Never use as a VM hook. A second offline run again showed CTRL `0x801` inside reset_done. The helper stopped before writing; after VFIO rebind, CTRL read `0xe01` with unchanged BAR addresses. The cause remains unknown. The updated helper skips redundant writes and rechecks the result. Six offline tests cover the helper; its resize write path remains unverified on hardware. No automatic MMIO rollback, VM interlock, VFIO integration or persistence is provided. A successful reset syscall does not imply restoration. Do not bind these prototypes to an active GPU or start a VM with mismatched BAR sizes. Even a dry-run reset can leave resources inconsistent.

## Build and tests

Requires matching kernel headers, GCC 12, make, binutils, kmod and Python 3. Run `bash build.sh` from the checkout. Override `KDIR` to point to a prepared kernel build directory. The vermagic test intentionally expects 6.8.4-2-pve. The build does not load modules or access GPUs. It runs 30 simulated transitions and 57 driver scenarios against mocked PCI/MMIO operations. The single-binding model also runs 27 histories of three resets (state retained, state lost with callbacks, or lost without callbacks), then pairs their results in 729 combinations. Both simulated devices use the GPU0 fixture independently, not concurrent VFIO devices. Only 4 pairs retain 16 GiB at every checkpoint. This is a test-only consistency rule, not a VM startup guard or probability estimate. The one-shot prototype cannot cover repeated destructive resets. `python3 restore/tests/model.py` also runs independently with GCC 12 and Python: it checks outcomes, read counts, write order, addresses and values across 432 state/failure combinations, 480 single-bit flips, 32 mixed readbacks and 10,000 seeded perturbations. It then verifies that 12 selected mutations of temporary source copies are detected. Mixed readbacks model partial visibility, not elapsed time. These tests do not model hardware timing, concurrent kernel activity or electrical faults.

Background: [CMP50HX unlock project](https://github.com/xrip/cmp50hx-unlock). Guest patches, firmware, kernel headers, VM configurations and hardware logs are not included.

License: GPL-2.0-only.
