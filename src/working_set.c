/*
 * Theme 1: working-set tracking and load control.
 *
 * Each process has its own reference clock (ref_count).  The last reference
 * time of every page is kept in last_ref[], so the working set is the number
 * of distinct pages referenced in the last cfg.working_set references.
 * Load control is checked every cfg.working_set references system-wide.
 */
#include "working_set.h"
#include "kernel.h"
#include "mem.h"
#include "sched.h"

static int refs_since_check = 0;

void working_set_record_ref(pcb_t *p, int page)
{
    if (cfg.working_set <= 0 || !p || page < 0 || page >= p->pages) return;
    p->ref_count++;
    p->last_ref[page] = p->ref_count;
    refs_since_check++;
}

void track_working_set(void)
{
    int window = cfg.working_set;
    if (window <= 0) return;

    for (int i = 0; i < nprocs; i++) {
        pcb_t *p = &procs[i];
        if (p->state == P_SUSPENDED) continue; /* keep stored until restored */
        if (p->state == P_TERMINATED || p->state == P_NEW) {
            p->working_set = 0;
            continue;
        }

        int cutoff = p->ref_count - window;
        int count = 0;
        for (int pg = 0; pg < p->pages; pg++) {
            int last = p->last_ref[pg];
            if (last > 0 && last > cutoff) count++;
        }
        p->working_set = count;
    }
}

static bool is_active(const pcb_t *p)
{
    return p->state == P_READY || p->state == P_RUNNING || p->state == P_WAITING;
}

static int active_count(void)
{
    int count = 0;
    for (int i = 0; i < nprocs; i++)
        if (is_active(&procs[i])) count++;
    return count;
}

static int total_working_set(void)
{
    int total = 0;
    for (int i = 0; i < nprocs; i++)
        if (is_active(&procs[i])) total += procs[i].working_set;
    return total;
}

static bool has_loading_frame(const pcb_t *p)
{
    for (int i = 0; i < nframes; i++)
        if (frames[i].used && frames[i].loading && frames[i].pid == p->pid)
            return true;
    return false;
}

static bool can_suspend(const pcb_t *p)
{
    if (p->state != P_READY) return false;
    if (p->wait_reason == W_PAGE || has_loading_frame(p)) return false;
    return true;
}

/* Pick the first suspendable process in the ready queue, from the front. */
pcb_t *determine_process(void)
{
    if (!sched || !sched->ready_at) return NULL;
    int n = sched->ready_count();
    for (int i = 0; i < n; i++) {
        pcb_t *p = sched->ready_at(i);
        if (p && can_suspend(p)) return p;
    }
    return NULL;
}

void suspend_process(int pid)
{
    pcb_t *p = proc_by_pid(pid);
    if (!p || p->state != P_READY) return;
    if (sched && sched->remove_ready) sched->remove_ready(p);
    mem_release(p);
    proc_set_state(p, P_SUSPENDED, W_NONE);
}

void restore_process(int pid)
{
    pcb_t *p = proc_by_pid(pid);
    if (!p || p->state != P_SUSPENDED) return;
    kernel_make_ready(p);
}

/* Restore suspended processes in increasing working-set order while each
 * one fits: total + stored working set <= number of frames. */
static void restore_suspended(int *total, const bool *skip)
{
    for (;;) {
        pcb_t *best = NULL;
        for (int i = 0; i < nprocs; i++) {
            pcb_t *p = &procs[i];
            if (p->state != P_SUSPENDED) continue;
            if (skip && skip[p->pid]) continue;
            if (*total + p->working_set > nframes) continue;
            if (!best || p->working_set < best->working_set) best = p;
        }
        if (!best) break;
        restore_process(best->pid);
        *total += best->working_set;
    }

    /* Never leave the simulation with only suspended processes. */
    if (active_count() == 0) {
        pcb_t *best = NULL;
        for (int i = 0; i < nprocs; i++) {
            pcb_t *p = &procs[i];
            if (p->state != P_SUSPENDED) continue;
            if (!best || p->working_set < best->working_set) best = p;
        }
        if (best) {
            restore_process(best->pid);
            *total += best->working_set;
        }
    }
}

static void reevaluate(void)
{
    bool suspended_now[MAX_PROCS + 1] = { false };
    int total = total_working_set();

    while (total >= nframes && active_count() > 1) {
        pcb_t *victim = determine_process();
        if (!victim) break; /* retry at the next interval */
        int ws = victim->working_set;
        int pid = victim->pid;
        suspend_process(pid);
        suspended_now[pid] = true;
        total -= ws;
    }
    restore_suspended(&total, suspended_now);
}

void working_set_tick(void)
{
    if (cfg.working_set <= 0) return;
    if (refs_since_check < cfg.working_set) return;
    refs_since_check = 0;
    track_working_set();
    reevaluate();
}

void working_set_process_exit(void)
{
    if (cfg.working_set <= 0) return;
    track_working_set();
    int total = total_working_set();
    restore_suspended(&total, NULL);
}

