#!/usr/bin/env python3
"""
genload.py: makes random workload files for ossim.

    python tools/genload.py --procs 12 --locality 0.9 --seed 1 -o workloads/gen.txt
    ./ossim workloads/gen.txt --sched rr --frames 32

Every process is a list of cpu bursts. Between two bursts there is a disk
request, an io wait or nothing. The file format is in include/workload.h.

The same options and the same seed always give the same file. Each part of the
workload has its own random generator, so changing one option (for example
--locality) leaves the other parts (bursts, arrivals, disk requests) as they
were. This makes it possible to compare runs that differ in one thing only.

With paging on, give ossim at least as many --frames as there are processes.
With fewer, a page can be evicted before its process runs again, over and over,
and the run may stop at --max-ticks with processes unfinished.

Use -o and not > in PowerShell: > writes a byte order mark at the start of the
file and ossim does not accept it.
"""
import argparse
import random
import sys

# Limits of the simulator, from include/sim.h.
MAX_PROCS = 64
MAX_OPS = 128
MAX_REFS = 512
MAX_PAGES = 1024

# n bursts have at most n - 1 other operations between them.
MAX_BURSTS = MAX_OPS // 2


def parse_args():
    ap = argparse.ArgumentParser(
        description="Generate a random workload file for ossim.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)

    g = ap.add_argument_group("processes")
    g.add_argument("--procs", type=int, default=8,
                   help="number of processes")
    g.add_argument("--arrival-gap", type=int, default=3,
                   help="mean ticks between two arrivals, 0 = all arrive at t=0")

    g = ap.add_argument_group("cpu bursts")
    g.add_argument("--bursts", type=int, default=6,
                   help="cpu bursts per process")
    g.add_argument("--burst-mean", type=int, default=8,
                   help="mean burst length in ticks")
    g.add_argument("--burst-dist", choices=["fixed", "uniform", "exp"], default="exp",
                   help="fixed: always the mean, uniform: 1 to 2*mean-1, "
                        "exp: many short bursts and a few long ones "
                        "(bursts are cut at %d ticks)" % MAX_REFS)

    g = ap.add_argument_group("I/O")
    g.add_argument("--disk-prob", type=float, default=0.5,
                   help="chance of a disk request between two bursts")
    g.add_argument("--io-prob", type=float, default=0.5,
                   help="chance of an io wait when there is no disk request")
    g.add_argument("--io-mean", type=int, default=5,
                   help="mean length of an io wait in ticks")

    g = ap.add_argument_group("page references")
    g.add_argument("--pages", type=int, default=16,
                   help="virtual pages per process")
    g.add_argument("--locality", type=float, default=0.9,
                   help="chance that a reference stays in the working set, "
                        "0 = any page, 1 = never leaves it")
    g.add_argument("--working-set", type=int, default=4,
                   help="pages in the working set (at most --pages)")

    g = ap.add_argument_group("disk requests")
    g.add_argument("--disk-pattern", choices=["random", "sequential", "hotspot"],
                   default="random",
                   help="random: any cylinder, sequential: each process reads "
                        "one cylinder after the other from its own start, "
                        "hotspot: all processes use the same few areas")
    g.add_argument("--hotspots", type=int, default=1,
                   help="number of areas for the hotspot pattern")
    g.add_argument("--cylinders", type=int, default=200,
                   help="disk size, must be the same as ossim --cylinders")

    g = ap.add_argument_group("output")
    g.add_argument("--seed", type=int, default=1, help="random seed")
    g.add_argument("-o", "--output", default="-", help="file to write, - = stdout")

    a = ap.parse_args()

    def need(ok, msg):
        if not ok:
            ap.error(msg)

    need(1 <= a.procs <= MAX_PROCS, "--procs must be in 1..%d" % MAX_PROCS)
    need(a.arrival_gap >= 0, "--arrival-gap must be >= 0")
    need(1 <= a.bursts <= MAX_BURSTS, "--bursts must be in 1..%d" % MAX_BURSTS)
    need(1 <= a.burst_mean <= MAX_REFS, "--burst-mean must be in 1..%d" % MAX_REFS)
    need(0 <= a.disk_prob <= 1, "--disk-prob must be in 0..1")
    need(0 <= a.io_prob <= 1, "--io-prob must be in 0..1")
    need(a.io_mean >= 1, "--io-mean must be >= 1")
    need(1 <= a.pages <= MAX_PAGES, "--pages must be in 1..%d" % MAX_PAGES)
    need(0 <= a.locality <= 1, "--locality must be in 0..1")
    need(1 <= a.working_set <= a.pages, "--working-set must be in 1..pages (%d)" % a.pages)
    need(a.cylinders >= 1, "--cylinders must be >= 1")
    need(1 <= a.hotspots <= a.cylinders, "--hotspots must be in 1..cylinders")
    return a


def rng_for(seed, part, pid):
    """A random generator for one part of one process. Since it depends on the
    pid, adding processes does not change the ones that were there before."""
    return random.Random("%d-%s-%d" % (seed, part, pid))


def burst_length(rng, dist, mean):
    if dist == "fixed":
        n = mean
    elif dist == "uniform":
        n = rng.randint(1, 2 * mean - 1)
    else:
        n = round(rng.expovariate(1 / mean))
    return min(max(n, 1), MAX_REFS)


def make_refs(rng, n, pages, locality, working):
    """n page references, one for each tick of the burst.

    With probability `locality` the page comes from the working set. Otherwise
    it is any page, and it takes the place of the oldest page of the working
    set. The list `working` is changed, so the working set lives on from one
    burst to the next."""
    refs = []
    for _ in range(n):
        if rng.random() < locality:
            page = rng.choice(working)
        else:
            page = rng.randrange(pages)
            if page not in working:
                working.pop(0)
                working.append(page)
        refs.append(page)
    return refs


def make_cylinders(rng, a):
    """The cylinders of one process, one for each gap between two bursts."""
    n = a.bursts - 1
    if a.disk_pattern == "random":
        return [rng.randrange(a.cylinders) for _ in range(n)]

    if a.disk_pattern == "sequential":
        start = rng.randrange(max(1, a.cylinders - n))
        return [(start + i) % a.cylinders for i in range(n)]

    # hotspot: the centres are the same for all processes. If every process
    # had its own, the head would still travel over the whole disk.
    centres = [a.cylinders * (2 * k + 1) // (2 * a.hotspots) for k in range(a.hotspots)]
    spread = a.cylinders * 0.025
    cylinders = []
    for _ in range(n):
        c = round(rng.gauss(rng.choice(centres), spread))
        cylinders.append(min(max(c, 0), a.cylinders - 1))
    return cylinders


def make_process(a, pid, arrive):
    """The lines of one process block."""
    burst_rng = rng_for(a.seed, "burst", pid)
    mem_rng = rng_for(a.seed, "mem", pid)
    io_rng = rng_for(a.seed, "io", pid)

    prio = rng_for(a.seed, "prio", pid).randint(1, 5)
    working = mem_rng.sample(range(a.pages), a.working_set)
    cylinders = make_cylinders(rng_for(a.seed, "disk", pid), a)

    lines = ["process p%d arrive=%d prio=%d pages=%d" % (pid, arrive, prio, a.pages)]
    for i in range(a.bursts):
        n = burst_length(burst_rng, a.burst_dist, a.burst_mean)
        refs = make_refs(mem_rng, n, a.pages, a.locality, working)
        lines.append("    cpu %d refs=%s" % (n, ",".join(map(str, refs))))
        if i == a.bursts - 1:
            break

        # Always draw all three numbers, also the ones that are not used, so
        # that --disk-prob and --io-prob do not shift the later draws.
        use_disk = io_rng.random() < a.disk_prob
        use_io = io_rng.random() < a.io_prob
        io_ticks = max(1, round(io_rng.expovariate(1 / a.io_mean)))
        if use_disk:
            lines.append("    disk %d" % cylinders[i])
        elif use_io:
            lines.append("    io %d" % io_ticks)
    lines.append("end")
    return lines


def make_workload(a):
    # All the settings, without the output file, so that the same settings
    # give the same file whatever its name is.
    options = " ".join("--%s %s" % (key.replace("_", "-"), value)
                       for key, value in vars(a).items() if key != "output")
    lines = ["# Made by tools/genload.py. To make it again:",
             "#   python tools/genload.py " + options,
             "# Run ossim with --cylinders %d." % a.cylinders]

    arrive = 0
    for pid in range(1, a.procs + 1):
        if pid > 1 and a.arrival_gap > 0:
            gap_rng = rng_for(a.seed, "arrive", pid)
            arrive += round(gap_rng.expovariate(1 / a.arrival_gap))
        lines.append("")
        lines += make_process(a, pid, arrive)
    return "\n".join(lines) + "\n"


def main():
    a = parse_args()
    text = make_workload(a)
    if a.output == "-":
        sys.stdout.write(text)
        return
    try:
        with open(a.output, "w", newline="\n") as f:
            f.write(text)
    except OSError as e:
        sys.exit("genload.py: cannot write '%s': %s" % (a.output, e.strerror))


if __name__ == "__main__":
    main()
