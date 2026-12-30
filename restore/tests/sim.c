// SPDX-License-Identifier: GPL-2.0
struct device_state { unsigned int stage, fail, count, bad; };
struct sample;
static int snapshot(struct device_state *, struct sample *);
static void put_reg(struct device_state *, unsigned int, unsigned int);
#include "../transition.h"
static int snapshot(struct device_state *d, struct sample *s)
{
    *s = (struct sample){0xe, 0x400, 0x80000000U, 0x400, 0x801};
    if (d->stage == 2 || d->fail == 1)
        *s = (struct sample){0xe, TARGET_CAP, TARGET_CFG, TARGET_CAP, TARGET_CTRL};
    if (d->fail == 2) s->cya = 8;
    if (d->fail == 3) s->ctrl = 0x800;
    if (d->fail == 4) s->cfg = 0x80000002U;
    if (d->fail == 5 && d->stage == 2) s->ctrl = 0x801;
    if (d->fail == 6 && d->stage == 1) return 0;
    if (d->fail == 7) return 0;
    if (d->fail == 8 && !d->stage) s->cya = 6;
    if (d->fail == 9 && d->stage == 2) s->pci_cap = 0x400;
    return 1;
}
static void put_reg(struct device_state *d, unsigned int o, unsigned int v)
{
    if ((!d->stage && (o != CYA || v != 0x30)) ||
        (d->stage == 1 && (o != CFG || v != 0x80000008U)) || d->stage > 1)
        d->bad = 1;
    d->count++; d->stage++;
}
int simulate(unsigned int fail, int armed, int commit)
{
    struct device_state d = {.fail=fail};
    int result = transition(&d, armed, commit);
    return 100*d.bad + 10*d.count + result;
}
