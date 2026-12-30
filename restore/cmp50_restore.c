// SPDX-License-Identifier: GPL-2.0
#include <linux/module.h>
#include <linux/pci.h>
#include <linux/bitfield.h>
#include <linux/sizes.h>

#define NAME "cmp50_restore"
#define MASK_BARS (BIT(0) | BIT(1) | BIT(3))
static bool commit;
module_param(commit, bool, 0400);
MODULE_PARM_DESC(commit, "Allow one offline restoration attempt per binding (default false)");

struct device_state {
    struct pci_dev *dev;
    void __iomem *page;
    u64 bar0, bar1, bar3;
    int entry;
    bool armed, consumed;
};
struct sample;
static int snapshot(struct device_state *d, struct sample *s);
static void put_reg(struct device_state *d, unsigned int offset, unsigned int value);
#include "transition.h"

static bool valid_bar(struct pci_dev *p, int idx, u64 bytes)
{
    struct resource *res = &p->resource[idx];
    int off = PCI_BASE_ADDRESS_0 + 4 * idx;
    u32 lo, hi = 0;

    if (!(res->flags & IORESOURCE_MEM) || !res->parent || !res->start ||
        !resource_contains(res->parent, res) || resource_size(res) != bytes ||
        !IS_ALIGNED(res->start, bytes) || pci_read_config_dword(p, off, &lo) ||
        (lo & PCI_BASE_ADDRESS_SPACE_IO))
        return false;
    if (!idx && (lo & (PCI_BASE_ADDRESS_MEM_TYPE_MASK | PCI_BASE_ADDRESS_MEM_PREFETCH)))
        return false;
    if (idx && (!(lo & PCI_BASE_ADDRESS_MEM_PREFETCH) ||
                (lo & PCI_BASE_ADDRESS_MEM_TYPE_MASK) != PCI_BASE_ADDRESS_MEM_TYPE_64 ||
                pci_read_config_dword(p, off + 4, &hi)))
        return false;
    return (((u64)hi << 32) | (lo & (u32)PCI_BASE_ADDRESS_MEM_MASK)) == pci_bus_address(p, idx);
}

static bool layout(struct pci_dev *p)
{
    u16 cmd;
    u32 id;

    return !pci_dev_is_disconnected(p) && p->current_state == PCI_D0 &&
           !pci_read_config_dword(p, PCI_VENDOR_ID, &id) && id == 0x1e0910de &&
           !pci_read_config_word(p, PCI_COMMAND, &cmd) &&
           (cmd & (PCI_COMMAND_MEMORY | PCI_COMMAND_MASTER)) == PCI_COMMAND_MEMORY &&
           valid_bar(p, 0, SZ_16M) && valid_bar(p, 1, SZ_16G) && valid_bar(p, 3, SZ_32M) &&
           !resource_overlaps(&p->resource[1], &p->resource[3]);
}

static int snapshot(struct device_state *d, struct sample *s)
{
    struct pci_dev *p = d->dev;

    /* A new, internally consistent layout can still invalidate our mapping. */
    if (p->resource[0].start != d->bar0 || p->resource[1].start != d->bar1 ||
        p->resource[3].start != d->bar3 || !layout(p) ||
        pci_read_config_dword(p, d->entry + PCI_REBAR_CAP, &s->pci_cap) ||
        pci_read_config_dword(p, d->entry + PCI_REBAR_CTRL, &s->ctrl) ||
        s->pci_cap == ~0U || s->ctrl == ~0U)
        return 0;
    s->cya = readl(d->page + CYA);
    s->cfg = readl(d->page + CFG);
    s->cap = readl(d->page + CAP);
    pci_info(p, "XVE=%08x/%08x/%08x PCI=%08x/%08x\n",
             s->cya, s->cfg, s->cap, s->pci_cap, s->ctrl);
    return s->cya != ~0U && s->cfg != ~0U && s->cap != ~0U;
}

static void put_reg(struct device_state *d, unsigned int offset, unsigned int value)
{
    writel(value, d->page + offset);
}

static int probe(struct pci_dev *p, const struct pci_device_id *id)
{
    struct device_state *d;
    struct sample s;
    int pos, ret;
    u32 first;

    if (!p->driver_override || strcmp(p->driver_override, NAME) ||
        strcmp(pci_name(p), "0000:05:00.0") || !p->bus->self ||
        strcmp(pci_name(p->bus->self), "0000:00:03.0") ||
        p->vendor != 0x10de || p->device != 0x1e09 ||
        p->subsystem_vendor != 0x10de || p->subsystem_device != 0x1554)
        return -ENODEV;
    if (!layout(p)) {
        u16 cmd = 0xffff;
        pci_read_config_word(p, PCI_COMMAND, &cmd);
        pci_err(p, "layout rejected power=%d cmd=%04x bars=%d/%d/%d overlap=%d\n",
                p->current_state, cmd, valid_bar(p, 0, SZ_16M), valid_bar(p, 1, SZ_16G),
                valid_bar(p, 3, SZ_32M), resource_overlaps(&p->resource[1], &p->resource[3]));
        return -EBUSY;
    }
    pos = pci_find_ext_capability(p, PCI_EXT_CAP_ID_REBAR);
    /* This board exposes BAR0, BAR1, BAR3 in that order. */
    if (!pos || pci_read_config_dword(p, pos + PCI_REBAR_CTRL, &first) ||
        FIELD_GET(PCI_REBAR_CTRL_NBAR_MASK, first) != 3 ||
        FIELD_GET(PCI_REBAR_CTRL_BAR_IDX, first) != 0)
        return -EINVAL;
    d = devm_kzalloc(&p->dev, sizeof(*d), GFP_KERNEL);
    if (!d)
        return -ENOMEM;
    ret = pci_request_selected_regions_exclusive(p, MASK_BARS, NAME);
    if (ret)
        return ret;
    d->dev = p;
    d->bar0 = p->resource[0].start;
    d->bar1 = p->resource[1].start;
    d->bar3 = p->resource[3].start;
    d->entry = pos + 8;
    d->page = pci_iomap_range(p, 0, 0x88000, 0x1000);
    if (!d->page || !snapshot(d, &s) || !target(&s)) {
        if (d->page)
            pci_iounmap(p, d->page);
        pci_release_selected_regions(p, MASK_BARS);
        return -EIO;
    }
    pci_set_drvdata(p, d);
    pci_info(p, "offline one-shot; commit=%d\n", commit);
    return 0;
}

static void remove_device(struct pci_dev *p)
{
    struct device_state *d = pci_get_drvdata(p);

    pci_set_drvdata(p, NULL);
    pci_iounmap(p, d->page);
    pci_release_selected_regions(p, MASK_BARS);
}

static void before_reset(struct pci_dev *p)
{
    struct device_state *d = pci_get_drvdata(p);
    struct sample s;

    d->armed = !d->consumed && snapshot(d, &s) && target(&s);
    d->consumed = true;
}

static void after_reset(struct pci_dev *p)
{
    struct device_state *d = pci_get_drvdata(p);
    bool armed = d->armed;
    enum outcome result;

    d->armed = false;
    result = transition(d, armed, commit);
    if (result == REFUSED || result == VERIFY_FAILED)
        pci_err(p, "STOP result=%d; keep VM stopped and inspect BARs\n", result);
    else
        pci_info(p, "result=%s\n", result == RESTORED ? "restored" :
                 result == OBSERVED ? "dry-run" : "unchanged");
}

static const struct pci_error_handlers handlers = {
    .reset_prepare = before_reset, .reset_done = after_reset,
};
static const struct pci_device_id ids[] = {
    { PCI_DEVICE_SUB(0x10de, 0x1e09, 0x10de, 0x1554) }, { }
};
static struct pci_driver cmp50_driver = {
    .name = NAME, .id_table = ids, .probe = probe, .remove = remove_device,
    .err_handler = &handlers,
};
module_pci_driver(cmp50_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("CMP50 GPU0 offline one-shot test only; no VFIO integration");
