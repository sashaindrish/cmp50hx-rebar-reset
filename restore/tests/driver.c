// SPDX-License-Identifier: GPL-2.0
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
extern int strcmp(const char *, const char *);
#define __iomem
#define BIT(i) (1U << (i))
#define module_param(...)
#define MODULE_PARM_DESC(...)
#define MODULE_LICENSE(...)
#define MODULE_DESCRIPTION(...)
#define module_pci_driver(...)
#define PCI_DEVICE_SUB(...) 0
#define pci_info(...) ((void)0)
#define pci_err(...) ((void)0)
#define PCI_D0 0
#define PCI_VENDOR_ID 0
#define PCI_COMMAND 4
#define PCI_COMMAND_MEMORY 2
#define PCI_COMMAND_MASTER 4
#define PCI_BASE_ADDRESS_0 16
#define PCI_BASE_ADDRESS_SPACE_IO 1
#define PCI_BASE_ADDRESS_MEM_PREFETCH 8
#define PCI_BASE_ADDRESS_MEM_TYPE_MASK 6
#define PCI_BASE_ADDRESS_MEM_TYPE_64 4
#define PCI_BASE_ADDRESS_MEM_MASK (~15U)
#define IORESOURCE_MEM 0x200
#define PCI_REBAR_CAP 4
#define PCI_REBAR_CTRL 8
#define PCI_REBAR_CTRL_NBAR_MASK 0xe0
#define PCI_REBAR_CTRL_BAR_IDX 7
#define FIELD_GET(m,v) (((v)&(m)) >> __builtin_ctz(m))
#define SZ_16M (16ULL<<20)
#define SZ_32M (32ULL<<20)
#define SZ_16G (16ULL<<30)
#define IS_ALIGNED(x,a) (!((x)&((a)-1)))
#define ENODEV 19
#define EBUSY 16
#define EINVAL 22
#define ENOMEM 12
#define EIO 5
struct resource { u64 start,end; int flags; struct resource *parent; };
struct pci_dev {
    const char *name, *driver_override;
    struct bus { struct pci_dev *self; } *bus;
    unsigned int vendor,device,subsystem_vendor,subsystem_device,current_state;
    struct resource resource[4];
    void *data;
};
struct pci_device_id { int dummy; };
struct pci_error_handlers { void (*reset_prepare)(struct pci_dev *), (*reset_done)(struct pci_dev *); };
struct pci_driver {
    const char *name;
    const struct pci_device_id *id_table;
    int (*probe)(struct pci_dev *, const struct pci_device_id *);
    void (*remove)(struct pci_dev *);
    const struct pci_error_handlers *err_handler;
};
#define resource_contains(a,b) ((a)->start <= (b)->start && (a)->end >= (b)->end)
#define resource_size(r) ((r)->end-(r)->start+1)
#define resource_overlaps(a,b) ((a)->start <= (b)->end && (b)->start <= (a)->end)
#define pci_bus_address(p,i) ((p)->resource[i].start)
#define pci_name(p) ((p)->name)
#define pci_dev_is_disconnected(p) disconnected
#define pci_set_drvdata(p,d) ((p)->data=(d))
#define pci_get_drvdata(p) ((p)->data)
#define pci_find_ext_capability(p,id) 0xbb0
#define devm_kzalloc(dev,n,gfp) (fail_alloc ? NULL : &storage)
#define pci_request_selected_regions_exclusive(p,m,n) (busy ? -16 : (reserved++,0))
#define pci_release_selected_regions(p,m) (reserved--)
#define pci_iomap_range(p,i,o,n) ((fail_map || (i)!=0 || (o)!=0x88000 || (n)!=4096) ? NULL : (mapped++,page))
#define pci_iounmap(p,a) do { if ((a)!=page || mapped!=1) bad++; mapped--; } while (0)
static struct device_state storage;
static int disconnected,fail_alloc,busy,fail_map,reserved,mapped,fail_offset;
static u32 page[1024],config[1024];
static int writes,bad,reads,inject;
#define pci_read_config_dword(p,o,v) ((o)==fail_offset ? 1 : (*(v)=config[(o)/4],0))
#define pci_read_config_word(p,o,v) pci_read_config_dword(p,o,v)
static u32 readl(void *addr)
{
    if (!mapped) bad++;
    reads++;
    return *(u32 *)addr;
}
static void writel(u32 value, void *addr)
{
    if (!mapped || reserved!=1 || writes>1) bad++;
    if (!writes++) {
        if (addr!=page+0x724/4 || value!=0x30) bad++;
        if (inject==1) page[0xbbc/4]=0x1234;
        if (inject==2) config[0xbbc/4]=0;
        if (inject==3) config[1]|=4;
        if (inject==4) disconnected=1;
        if (inject==5) fail_offset=0xbc0;
        if (inject==6) page[0x724/4]=8;
        if (inject==7) page[0xdcc/4]=0x80000002U;
        if (inject==8) config[0xbc0/4]=0xe01;
        if (inject==9) page[0xbbc/4]=config[0xbbc/4]=0x7fc00;
    } else {
        if (addr!=page+0xdcc/4 || value!=0x80000008U) bad++;
        page[0xdcc/4]=value;
        page[0xbbc/4]=config[0xbbc/4]=0x7fc00;
        config[0xbc0/4]=0xe01;
    }
}
#include "cmp50_restore.c"

static void state(int full)
{
    page[0x724/4]=14;
    page[0xdcc/4]=full ? 0x80000008U : 0x80000000U;
    config[0xbbc/4]=page[0xbbc/4]=full ? 0x7fc00 : 0x400;
    config[0xbc0/4]=full ? 0xe01 : 0x801;
}
int scenario(int n)
{
    struct pci_dev root={.name="0000:00:03.0"};
    struct bus bus={&root};
    struct resource window={0,~0ULL,IORESOURCE_MEM,NULL};
    struct pci_dev p={"0000:05:00.0","cmp50_restore",&bus,0x10de,0x1e09,0x10de,0x1554,0,
        {{0xc5000000,0xc5ffffff,512,&window},{0x380400000000,0x3807ffffffff,512,&window},
         {0},{0x380200000000,0x380201ffffff,512,&window}},NULL};
    const struct pci_error_handlers *h=cmp50_driver.err_handler;
    storage=(struct device_state){0};
    disconnected=fail_alloc=busy=fail_map=reserved=mapped=writes=bad=reads=inject=0;
    fail_offset=-1;
    config[0]=0x1e0910de; config[1]=0x103; config[4]=0xc5000000;
    config[5]=config[7]=12; config[6]=0x3804; config[8]=0x3802;
    config[0xbb8/4]=0x460;
    state(1); commit=n!=1;
    switch(n) {
    case 2: p.name="0000:01:00.0"; break;
    case 3: p.driver_override=NULL; break;
    case 4: bus.self=NULL; break;
    case 5: p.subsystem_device++; break;
    case 6: p.current_state=5; break;
    case 7: config[1]|=4; break;
    case 8: config[1]&=~2U; break;
    case 9: config[6]++; break;
    case 10: p.resource[1].end--; break;
    case 11: p.resource[0].parent=NULL; break;
    case 12: window.end=p.resource[1].end-1; break;
    case 13: config[0xbb8/4]=0; break;
    case 14: fail_alloc=1; break;
    case 15: busy=1; break;
    case 16: fail_map=1; break;
    case 17: state(0); break;
    case 18: fail_offset=0xbbc; break;
    case 19: disconnected=1; break;
    case 20: config[8]=0x3804; p.resource[3].start=0x380400000000; p.resource[3].end=0x380401ffffff; break;
    case 35: config[4]|=4; break; /* 64-bit BAR0 would consume BAR1 */
    case 36: config[4]|=8; break; /* unexpected prefetchable BAR0 */
    case 37: config[4]|=2; break; /* legacy low-memory BAR */
    case 38: config[7]&=~8U; break;
    case 39: config[5]&=~4U; break;
    case 40: config[0]=~0U; break;
    case 41: fail_offset=4; break;
    case 42: root.name="0000:00:01.0"; break;
    case 43: p.driver_override="vfio-pci"; break;
    case 44: config[6]=~0U; break;
    }
    int rc=cmp50_driver.probe(&p,NULL);
    if ((n>=2 && n<=20) || (n>=35 && n<=44)) {
        return !rc || p.data || writes || bad || reserved || mapped || (n!=17 && reads) ? -1 : 0;
    }
    if (rc || !p.data || mapped!=1 || reserved!=1) return -2;
    if (n>=100) {
        /* Three startup phases; each digit indicates retained/reset/bypassed. */
        int events=n-100, sizes=0;
        for (int i=0; i<3; i++, events/=3) {
            int event=events%3;
            if (event!=2) h->reset_prepare(&p);
            if (event) state(0);
            if (event!=2) h->reset_done(&p);
            if (config[0xbc0/4]==0xe01 && config[0xbbc/4]==0x7fc00 &&
                page[0xdcc/4]==0x80000008U && page[0xbbc/4]==0x7fc00)
                sizes |= 1<<i;
        }
        cmp50_driver.remove(&p);
        return bad || mapped || reserved || p.data ? -4 : 10*writes+sizes;
    }
    if (n==21) state(0);
    if (n!=22) h->reset_prepare(&p);
    state(n==23);
    if (n==24) page[0x724/4]=8;
    if (n==25) config[1]|=4;
    if (n>=26 && n<=34) inject=n-25;
    int prior=reads;
    switch(n) {
    case 45: p.current_state=3; break;
    case 46: p.current_state=5; break;
    case 47: disconnected=1; break;
    case 48: config[1]&=~2U; break;
    case 49: config[4]+=0x1000000; break;
    case 50: config[6]+=4; break;
    case 51: p.resource[1].end--; break;
    case 52: config[4]+=0x1000000; p.resource[0].start+=SZ_16M; p.resource[0].end+=SZ_16M; break;
    case 53: config[6]+=4; p.resource[1].start+=SZ_16G; p.resource[1].end+=SZ_16G; break;
    case 54: config[7]+=SZ_32M; p.resource[3].start+=SZ_32M; p.resource[3].end+=SZ_32M; break;
    case 55: fail_offset=0xbc0; break;
    case 56: fail_offset=0xbbc; break;
    }
    h->reset_done(&p);
    if (n>=45 && reads!=prior) return -5;
    int first=writes;
    state(0); h->reset_done(&p);
    if (n!=22) {
        state(1); h->reset_prepare(&p); state(0); h->reset_done(&p);
    }
    cmp50_driver.remove(&p);
    return bad || writes!=first || reserved || mapped || p.data ? -3 : writes;
}
