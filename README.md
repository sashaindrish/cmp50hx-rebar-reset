# cmp50hx-rebar-reset

[Русское описание](README.ru.md) · [Recovery and LAN clients](OPERATIONS.ru.md)

Current PCIe result: both CMP 50HX links train to Gen2 (5 GT/s, x16/x8) automatically on guest boot. Details, tests and review of earlier attempts: [PCIE_GEN2.ru.md](PCIE_GEN2.ru.md) (Russian). Bandwidth measurements: [PCIE_SPEED.ru.md](PCIE_SPEED.ru.md) (Russian). Full report with tables and diagrams: [REPORT_GEN2.ru.md](REPORT_GEN2.ru.md) (Russian).

On the existing Debian VM, run `sudo bash redeploy.sh` to back up and restore panel, monitor and SSH forwarding policy. Requires the mounted runtime, drivers and weights. For OS loss use a verified full VM backup, never start clones sharing GPU or IP. On Linux clients install the user unit `opencode/strata-tunnel.service` after approving the dedicated public key and verifying the host fingerprint. Run `python3 opencode/connect.py` to back up and merge JSON settings. The client runs tools locally.

Read-only monitor: `strata-monitor.service` runs `monitor.py` alongside `monitor.html` in the panel directory. Set `MONITOR_IP=` to the interface address in `/etc/strata-monitor.conf`. HTTP port 80 serves only `/` and `/status` without authentication; restrict access upstream. Controls remain local.

[Agent setup and usage](opencode/README.md) · [Config](opencode/agents.json). The `paired` profile now uses 32K; a 24,961-token input returned the marker in 99.54 seconds.

Earlier `STRATA_PROFILE=paired` test: x16 main, x8 helper, 16K, one slot. Run `python3 bench-slots.py` in guest: warmup then three trials each, 96 tokens per request, median including queue time. Default 27.76/27.87 tokens/s (single/aggregate pair), paired 28.23/28.18, one GPU with two slots 20.64/15.75. Short numeric copy workload, not a coding quality test.

Panel: `STRATA_PROFILE=development` selects verified local shards under `/srv/strata/runtime/incoming`, 32768 context and two slots. Check `strata launch --plan --model-path /srv/strata/runtime/incoming` before enabling. Unset the variable for the original 8192 single-slot profile. Check the ID and context at `/v1/models` after switching.

Additional pre-boot test: with idle VFIO groups, bus mastering off and D0 held, standard retraining with both ends targeting 5 GT/s left GPU status at `0x1101` (x16) and `0x1081` (x8). Temporary Extended Sync on x16 made no difference. Temporary controls were restored. This does not test retraining during guest operation.

Run `python3 bench-link.py` inside the idle guest with the panel ready at 140 W. Four alternating trials per buffer type, 64 synchronous copies of 16 MiB per direction, CRC on the last round trip. Median H2D/D2H GiB/s, pageable → pinned: x16 2.873/3.039 → 2.896/3.105; x8 1.464/1.524 → 1.464/1.553. Both remained Gen1. Across 13 complete dual-card boots, nine retained Gen2 capability but failed retraining; four dropped capability between post-booter and gsp-ready. Capability is not negotiated speed.

`cmp-link.py` is a site-specific Proxmox pre-start hook for VM 1003. On idle VFIO-bound GPUs advertising Gen2 it sets only the physical root target before boot. Other bound GPUs and Gen1-only links are skipped. For unbound GPUs with both endpoints advertising Gen2 it requests one retrain per eligible link before VFIO, restoring targets on a stable Gen1 fallback. `observe-link.py` samples configuration read-only for 35 seconds (capability, target, speed, width, training). Setting the root target on GPU0 alone produced ADOPT_PASS only there; setting both produced two passes but neither physical link reached Gen2. Removing the hook does not revert existing targets. A failed inspection requires manual review. Cold boot BAR preparation is separate. Both links stayed at Gen1 in those tests; the final Gen2 solution is described in [PCIE_GEN2.ru.md](PCIE_GEN2.ru.md). Never run during VM operation. Remove with `qm set 1003 --delete hookscript`.

Experimental Linux PCI reset diagnostics and offline BAR1 restoration prototype for NVIDIA CMP 50HX (TU102). **Not a VFIO driver or a production fix.**

On the test system, FLR and secondary bus reset changed ReBAR Control from 16 GiB to 256 MiB while Linux retained a 16 GiB resource. `observer/` records PCI state around resets. `restore/` tests a single guarded recovery attempt per binding. `trace-reset.py` records kernel function calls via tracefs; `check-sequence.py` analyzes a specifically marked VM 1003 cycle, not arbitrary traces. Function traces do not identify individual devices.

## Status and safety

Target: Linux 6.8.4-2-pve, PCI 10de:1e09, subsystem 10de:1554. Device and upstream port addresses are intentionally restricted to the original test topology. An earlier diagnostic build reached `result=dry-run` on hardware. The first offline hardware write restored CAP `0x7fc00`, but CTRL stayed `0x801` (256 MiB). This is a verification failure, not success. `restore/offline.py` tests a separate Linux sysfs resize on an unbound GPU after module removal. By default it checks preconditions only. Its explicit `--apply-offline` mode can reassign PCI resources and cannot undo a failed operation. Use only under exclusive maintenance with VM 1003 stopped and restart attempts excluded. Never use as a VM hook. A second offline run again showed CTRL `0x801` inside reset_done. The helper stopped before writing; after VFIO rebind, CTRL read `0xe01` with unchanged BAR addresses. A subsequent instrumented run narrowed the transition to VFIO **unbind**, before rebind. CTRL read `0x801` after reset and immediately before detach. During detach two GPU0 runtime resumes were each followed by `pci_restore_state` and a same-task `pci_write_config_dword(0xbc0, 0xe01)` attempt. The unbound card read `0xe01` without a sysfs resize in this interval. The write probe did not record BDF or return status; the exact successful write is unknown. The earlier reset path also attempted `0xe01` but read back `0x801`. This does not demonstrate recovery while VFIO is active. The updated helper skips redundant writes and rechecks the result. Six offline tests cover the helper; its resize write path remains unverified on hardware. No automatic MMIO rollback, VM interlock, VFIO integration or persistence is provided. A successful reset syscall does not imply restoration. Do not bind these prototypes to an active GPU or start a VM with mismatched BAR sizes. Even a dry-run reset can leave resources inconsistent.

## Restore ordering

`python3 check-pm.py` compares two hypotheses across 16 combinations. Pass a marked GPU0 trace path to also check event order and CTRL readbacks, not per-write attribution. In [upstream Linux 6.8 PCI Core](https://github.com/torvalds/linux/blob/v6.8/drivers/pci/pci.c), `pci_restore_state()` requires `state_saved` and clears it before `reset_done`. Calling it again without a fresh save does nothing. This is upstream analysis, not confirmation of identical PVE sources.

Proposed control (not implemented): after mask recovery on idle GPU0 with the VM stopped, test one size selection in D0 without a power transition. Require exclusive ownership, no DMA, memory decoding disabled during selection, BAR address and size checks before and after, BDF and write result attribution and CTRL readback before detach. A power change confounds the result. Reading `0xe01` without resume would show resume was unnecessary in that trial; `0x801` does not prove necessity. On mismatch stop and restore consistent 256 MiB before starting the VM. Never manually override `state_saved`.

## Local inference benchmark

`python3 bench-ollama.py NAME 32768 --batch 256 --count 5` requires an idle service, an installed local profile and two GPUs each enforcing 170 W. Use an exclusive test window: it loads and unloads the profile and does not lock out concurrent clients. Temperatures are checked between requests, not continuously. Median columns: input and generation tokens/s, seconds to first nonempty text. Warmup excluded.

With 32768 context, 1278 input and 128 output tokens at 170 W per card the repeated baseline measured 870.3 / 29.87 / 1.965 (3 requests); the `num_batch=256` profile measured 1339.4 / 29.87 / 1.398 (5 requests). Of 128, 256, 512 and 1024, 256 had the best input throughput. This does not measure output quality, full context or concurrency. BAR1 remained 256 MiB.

## GPU Hush profile comparison

`--watts` checks both limits (default 140) without changing them. `window` records guest request timestamps; request 0 is warmup. In two short six-request runs at batch 256, eco (120 W, 1350 MHz) reached 24.61 and 22.39 tokens/s, performance (140 W, 1650 MHz) 29.00 and 28.93. Both clock and power limits varied. In the second run sampling both cards about once per second gave approximately 11.93 and 11.41 J per output token respectively, including prefill but excluding warmup and the rest of the server. The difference is too small to establish savings. Peak sampled temperature was 66 °C; sound pressure was not measured. [GPU Hush](https://github.com/sashaindrish/gpu-hush) controlled fans automatically.

## Power sweep

Six warm requests, batch 256, input 1278, output 128, context 32768. 140 W uses a 1650 MHz cap, higher profiles use automatic clocks. Medians and peak sampled sensors:

| W per card | Input tok/s | Output tok/s | First text s | °C | Fan % | J/output token |
|---:|---:|---:|---:|---:|---:|---:|
|140|1244|28.63|1.537|64|71|11.52|
|170|1366|29.76|1.403|70|70|13.48|
|200|1454|30.18|1.412|75|92|15.23|

Energy estimates include both GPUs during request windows including prefill, excluding loading and the rest of the server. Sequential runs, not thermal equilibrium. Transients can exceed power limits. Restored 140 W afterwards.

## Local panel and optional bot

`panel.py` and `panel.html` run as `strata` with a fixed CLI path `/srv/strata/runtime/control/bin/strata`. `strata-panel.service` starts the panel and attempts to load the 8K profile when GPUs are idle. Ports 11450 and 11451 are for a trusted host only: local processes can control the panel. Never expose them publicly. Use `ssh -N -L 11451:127.0.0.1:11451 user@guest` and `http://127.0.0.1:11451/`. Avoid simultaneous heavy inference in another service.

Optional `bridge.py` uses `strata-bridge.service` and `/etc/strata-bridge.json` provisioned interactively by `sudo /usr/local/sbin/strata-setup`. Outbound HTTPS to the messaging API is required. Owner private chat only; messages pass through the external service. Commands: `/status`, `/on`, `/off` with `/confirm`, `/cancel`, `/new`. Tests: `python3 -B test_bridge.py`. Never commit credentials.

## Build and tests

Requires matching kernel headers, GCC 12, make, binutils, kmod and Python 3. Run `bash build.sh` from the checkout. Override `KDIR` to point to a prepared kernel build directory. The vermagic test intentionally expects 6.8.4-2-pve. The build does not load modules or access GPUs. It runs 30 simulated transitions and 57 driver scenarios against mocked PCI/MMIO operations. The single-binding model also runs 27 histories of three resets (state retained, state lost with callbacks, or lost without callbacks), then pairs their results in 729 combinations. Both simulated devices use the GPU0 fixture independently, not concurrent VFIO devices. Only 4 pairs retain 16 GiB at every checkpoint. This is a test-only consistency rule, not a VM startup guard or probability estimate. The one-shot prototype cannot cover repeated destructive resets. `python3 restore/tests/model.py` also runs independently with GCC 12 and Python: it checks outcomes, read counts, write order, addresses and values across 432 state/failure combinations, 480 single-bit flips, 32 mixed readbacks and 10,000 seeded perturbations. It then verifies that 12 selected mutations of temporary source copies are detected. Mixed readbacks model partial visibility, not elapsed time. These tests do not model hardware timing, concurrent kernel activity or electrical faults.

Background: [CMP50HX unlock project](https://github.com/xrip/cmp50hx-unlock). Guest patches, firmware, kernel headers, VM configurations and hardware logs are not included.

License: GPL-2.0-only.
