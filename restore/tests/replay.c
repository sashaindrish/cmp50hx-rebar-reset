// SPDX-License-Identifier: GPL-2.0-only
struct device_state {
    const unsigned *frames;
    unsigned fail, reads, writes, bad;
};
struct sample;
static int snapshot(struct device_state *, struct sample *);
static void put_reg(struct device_state *, unsigned, unsigned);
#include "transition.h"

static int snapshot(struct device_state *d, struct sample *s)
{
    unsigned i = d->reads++;
    if (i >= 3 || i != d->writes) {
        d->bad = 1;
        return 0;
    }
    if (i == d->fail) return 0;
    const unsigned *v = d->frames + 5*i;
    *s = (struct sample){v[0], v[1], v[2], v[3], v[4]};
    return 1;
}

static void put_reg(struct device_state *d, unsigned off, unsigned val)
{
    unsigned i = d->writes++;
    if (i >= 2 || d->reads != i+1 || off != (i ? 0xdccU : 0x724U) ||
        val != (i ? 0x80000008U : 0x30U)) d->bad = 1;
}

int replay(const unsigned *frames, unsigned fail, int armed, int commit)
{
    struct device_state d = {.frames=frames, .fail=fail};
    int result = transition(&d, armed, commit);
    return d.bad ? -1 : result + (int)(10*d.writes + 100*d.reads);
}
