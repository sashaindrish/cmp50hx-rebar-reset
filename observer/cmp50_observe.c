// SPDX-License-Identifier: GPL-2.0
#include <linux/module.h>
#include <linux/pci.h>
#include <linux/bitfield.h>

#define OBS_NAME "cmp50_observe"

static void snapshot(struct pci_dev *dev, const char *phase)
{
    int pos = pci_find_ext_capability(dev, PCI_EXT_CAP_ID_REBAR);
    u32 ctrl, cap;
    u16 cmd;

    unsigned int count = 0, i;
    if (pos && !pci_read_config_dword(dev, pos + PCI_REBAR_CTRL, &ctrl) && ctrl != ~0U)
        count = FIELD_GET(PCI_REBAR_CTRL_NBAR_MASK, ctrl);
    for (i = 0; i < count && i < PCI_STD_NUM_BARS; ++i, pos += 8) {
        if (pci_read_config_dword(dev, pos + PCI_REBAR_CTRL, &ctrl) || ctrl == ~0U)
            break;
        if (FIELD_GET(PCI_REBAR_CTRL_BAR_IDX, ctrl) == 1 &&
            !pci_read_config_dword(dev, pos + PCI_REBAR_CAP, &cap) && cap != ~0U &&
            !pci_read_config_word(dev, PCI_COMMAND, &cmd))
            goto found;
    }
    pci_warn(dev, "%s: no readable BAR1 control\n", phase);
    return;
found:
    pci_info(dev, "%s: cmd=%04x cap=%08x ctrl=%08x size_index=%u resource_bytes=%llu\n",
             phase, cmd, cap, ctrl, (unsigned int)FIELD_GET(PCI_REBAR_CTRL_BAR_SIZE, ctrl),
             (unsigned long long)pci_resource_len(dev, 1));
}

static int observe_probe(struct pci_dev *dev, const struct pci_device_id *id)
{
    u16 cmd;

    if (!dev->driver_override || strcmp(dev->driver_override, OBS_NAME) ||
        strcmp(pci_name(dev), "0000:05:00.0") || dev->vendor != 0x10de ||
        dev->device != 0x1e09 || dev->subsystem_vendor != 0x10de ||
        dev->subsystem_device != 0x1554)
        return -ENODEV;
    if (pci_read_config_word(dev, PCI_COMMAND, &cmd) || (cmd & PCI_COMMAND_MASTER))
        return -EBUSY;
    snapshot(dev, "probe");
    return 0;
}

static void before_reset(struct pci_dev *dev) { snapshot(dev, "prepare"); }
static void after_reset(struct pci_dev *dev) { snapshot(dev, "done"); }

static const struct pci_error_handlers handlers = {
    .reset_prepare = before_reset,
    .reset_done = after_reset,
};
static const struct pci_device_id ids[] = {
    { PCI_DEVICE_SUB(0x10de, 0x1e09, 0x10de, 0x1554) }, { }
};
static struct pci_driver observer = {
    .name = OBS_NAME,
    .id_table = ids,
    .probe = observe_probe,
    .err_handler = &handlers,
};
module_pci_driver(observer);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Offline PCI reset observer; not a VFIO driver");
