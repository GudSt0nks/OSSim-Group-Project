/*
 * disk.c: one disk, one head, one request served at a time.
 *
 * FCFS is given.
 * TODO checkpoint 2:
 *   SSTF    the request nearest to the head.
 *   SCAN    keep going in the current direction, go to the edge of the
 *           disk, then turn around. Tell disk_kick() about the trip to the
 *           edge with via[] (see disk.h) so it is counted.
 *   C-LOOK  serve requests in the current direction up to the last one,
 *           then jump to the lowest request and go on.
 * Each one is a pick() function over the pending requests.
 * workloads/disk_textbook.txt with --head and --direction gives the
 * textbook numbers.
 */
#include <stdlib.h>
#include <string.h>
#include "disk.h"
#include "event.h"
#include "kernel.h"
#include "mem.h"

disk_sched_t *disk_sched = NULL;
long disk_total_movement = 0, disk_served = 0, disk_wait_total = 0;

static dreq_t pending[MAX_DISK_REQ];
static int    npending = 0;
static dreq_t active;
static bool   busy = false;
static int    head = 0;
static int    direction = +1;

/* FCFS */
static void fcfs_init(void) {}
static int  fcfs_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)p; (void)n; (void)h; (void)dir; (void)via;
    return 0;                                   /* the oldest request */
}
static disk_sched_t ds_fcfs = { "fcfs", fcfs_init, fcfs_pick };

/* SSTF
 * TODO: return the index with the smallest |cylinder - h|. Can a request
 * starve? Say something about it in your report (Sec. 11.2.2). *//* SSTF */
static void sstf_init(void) {}
static int  sstf_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)dir; (void)via;
    int best = 0;
    int best_dist = abs(p[0].cylinder - h);
    int ties = 1;

    for (int i = 1; i < n; i++) {
        int d = abs(p[i].cylinder - h);
        if (d < best_dist) {
            best = i;
            best_dist = d;
            ties = 1;
        } else if (d == best_dist) {
            ties++;
            if (rand() % ties == 0) { // break ties randomly
                best = i;
            }
        }
    }
    return best;
}
static disk_sched_t ds_sstf = { "sstf", sstf_init, sstf_pick };

/* SCAN */
static void scan_init(void) {}
static int  scan_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    int best = -1;
    int best_dist = 0;

    for (int i = 0; i < n; i++) {
        int diff = p[i].cylinder - h;
        if ((*dir > 0 && diff >= 0) || (*dir < 0 && diff <= 0)) {
            int d = abs(diff);
            if (best < 0 || d < best_dist) {
                best = i;
                best_dist = d;
            }
        }
    }
    if (best >= 0) return best;

    via[0] = (*dir > 0) ? (cfg.cylinders - 1) : 0;
    *dir = -*dir;

    for (int i = 0; i < n; i++) {
        int d = abs(p[i].cylinder - via[0]);
        if (best < 0 || d < best_dist) {
            best = i;
            best_dist = d;
        }
    }
    return best;
}
static disk_sched_t ds_scan = { "scan", scan_init, scan_pick };

/* C-SCAN */
static void cscan_init(void) {}
static int  cscan_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    int best = -1;
    int best_dist = 0;

    for (int i = 0; i < n; i++) {
        int diff = p[i].cylinder - h;
        if ((*dir > 0 && diff >= 0) || (*dir < 0 && diff <= 0)) {
            int d = abs(diff);
            if (best < 0 || d < best_dist) {
                best = i;
                best_dist = d;
            }
        }
    }
    if (best >= 0) return best;

    if (*dir > 0) {
        via[0] = cfg.cylinders - 1;
        via[1] = 0;
    } else {
        via[0] = 0;
        via[1] = cfg.cylinders - 1;
    }

    for (int i = 0; i < n; i++) {
        int d = abs(p[i].cylinder - via[1]);
        if (best < 0 || d < best_dist) {
            best = i;
            best_dist = d;
        }
    }
    return best;
}
static disk_sched_t ds_cscan = { "cscan", cscan_init, cscan_pick };

static disk_sched_t *all[] = { &ds_fcfs, &ds_sstf, &ds_scan, &ds_cscan };

void disk_select_sched(const char *name)
{
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++)
        if (strcmp(all[i]->name, name) == 0) { disk_sched = all[i]; disk_sched->init(); return; }
    die("unknown disk scheduler '%s' (fcfs, sstf, scan, cscan)", name);
}

/* C-LOOK */
static void clook_init(void) {}
static int  clook_pick(const dreq_t *p, int n, int h, int *dir, int via[2])
{
    (void)via;
    int best = -1;
    int best_dist = 0;

    /* 1. Look for the closest request in the current direction. */
    for (int i = 0; i < n; i++) {
        int diff = p[i].cylinder - h;
        if ((*dir > 0 && diff >= 0) || (*dir < 0 && diff <= 0)) {
            int d = abs(diff);
            if (best < 0 || d < best_dist) {
                best = i;
                best_dist = d;
            }
        }
    }
    if (best >= 0) return best;

    /* 2. None ahead: wrap directly to the opposite extreme request. */
    best = 0;
    for (int i = 1; i < n; i++) {
        if (*dir > 0) {
            if (p[i].cylinder < p[best].cylinder) best = i;
        } else {
            if (p[i].cylinder > p[best].cylinder) best = i;
        }
    }
    return best;
}
static disk_sched_t ds_clook = { "clook", clook_init, clook_pick };

void disk_select_sched(const char *name)
{
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++)
        if (strcmp(all[i]->name, name) == 0) { disk_sched = all[i]; disk_sched->init(); return; }
    die("unknown disk scheduler '%s' (fcfs, sstf, scan, cscan, clook)", name);
}


void disk_init(void)
{
    if (cfg.cylinders <= 0) die("--cylinders must be positive");
    if (cfg.head < 0 || cfg.head >= cfg.cylinders)
        die("--head must be in 0..%d", cfg.cylinders - 1);
    if (cfg.seek_speed <= 0) die("--seek-speed must be positive");
    if (cfg.seek_cost < 0 || cfg.transfer_cost < 0) die("disk costs must be >= 0");
    npending = 0; busy = false; head = cfg.head; direction = cfg.direction;
}

int  disk_head(void)    { return head; }
int  disk_pending(void) { return npending; }
bool disk_busy(void)    { return busy; }

/* If the disk is free, take the next request, move the head and add the
 * event for when it will be done. */
void disk_kick(void)
{
    if (busy || npending == 0) return;
    int via[2] = { -1, -1 };
    int i = disk_sched->pick(pending, npending, head, &direction, via);
    if (i < 0 || i >= npending) die("disk scheduler returned bad index %d", i);
    active = pending[i];
    for (int j = i; j < npending - 1; j++) pending[j] = pending[j + 1];
    npending--;

    long move = 0;
    int  at = head;
    for (int k = 0; k < 2; k++) {
        if (via[k] < 0) continue;
        if (via[k] >= cfg.cylinders) die("disk scheduler: via cylinder %d out of range", via[k]);
        move += labs((long)via[k] - at);
        at = via[k];
    }
    move += labs((long)active.cylinder - at);
    disk_total_movement += move;
    disk_wait_total     += now - active.submitted;
    head = active.cylinder;
    busy = true;
    tick_t service = (move * cfg.seek_cost + cfg.seek_speed - 1) / cfg.seek_speed
                     + cfg.transfer_cost;
    if (service < 1) service = 1;
    trace("DISK start %s P%d cyl %d (move %ld, done at t=%ld)",
          active.type == DR_PAGEIN ? "page-in" : "file-io",
          active.pid, active.cylinder, move, now + service);
    event_push(now + service, EV_DISK_DONE, active.pid);
}

void disk_submit(dreq_t r)
{
    if (npending >= MAX_DISK_REQ) die("disk queue overflow");
    if (r.cylinder < 0 || r.cylinder >= cfg.cylinders)
        die("P%d: cylinder %d out of range 0..%d", r.pid, r.cylinder, cfg.cylinders - 1);
    r.submitted = now;
    pending[npending++] = r;
    pcb_t *p = proc_by_pid(r.pid);
    if (p) p->disk_requests++;
    trace("DISK submit %s P%d cyl %d (queue %d)",
          r.type == DR_PAGEIN ? "page-in" : "file-io", r.pid, r.cylinder, npending);
}

void disk_on_complete(void)
{
    if (!busy) die("EV_DISK_DONE while the disk is idle");
    busy = false;
    disk_served++;
    pcb_t *p = proc_by_pid(active.pid);
    if (!p) die("disk completion for unknown pid %d", active.pid);

    if (active.type == DR_PAGEIN) {
        mem_install(active.frame);
        kernel_make_ready(p);              /* it will retry the same reference */
    } else {
        kernel_advance(p);                 /* the `disk C` op is done */
    }
    /* The kernel starts the next request with disk_kick() after all events
     * of this tick, so requests that arrive now also have a chance. */
}

