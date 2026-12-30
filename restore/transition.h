/* SPDX-License-Identifier: GPL-2.0 */
#ifndef CMP50_TRANSITION_H
#define CMP50_TRANSITION_H

#define CYA 0x724
#define CAP 0xbbc
#define CFG 0xdcc
#define TARGET_CFG 0x80000008U
#define TARGET_CAP 0x7fc00U
#define TARGET_CTRL 0xe01U

struct sample {
    unsigned int cya, cap, cfg, pci_cap, ctrl;
};

enum outcome { REFUSED, OBSERVED, UNCHANGED, RESTORED, VERIFY_FAILED };

static inline int target(const struct sample *s)
{
    return s->cap == TARGET_CAP && s->cfg == TARGET_CFG &&
           s->pci_cap == TARGET_CAP && s->ctrl == TARGET_CTRL && s->cya == 0xe;
}

/* The same transition is compiled against a fake register bank in tests. */
static enum outcome transition(struct device_state *d, int armed, int commit)
{
    struct sample s;

    if (!armed || !snapshot(d, &s))
        return REFUSED;
    if (target(&s))
        return UNCHANGED;
    if (s.pci_cap != 0x400 || s.ctrl != 0x801 || s.cap != 0x400 ||
        s.cfg != 0x80000000U || (s.cya != 6 && s.cya != 0xe))
        return REFUSED;
    if (!commit)
        return OBSERVED;
    put_reg(d, CYA, 0x30);
    if (!snapshot(d, &s) || (s.cya != 6 && s.cya != 0xe) ||
        s.cap != 0x400 || s.pci_cap != 0x400 ||
        s.cfg != 0x80000000U || s.ctrl != 0x801)
        return VERIFY_FAILED;
    put_reg(d, CFG, TARGET_CFG);
    return snapshot(d, &s) && target(&s) ? RESTORED : VERIFY_FAILED;
}
#endif
