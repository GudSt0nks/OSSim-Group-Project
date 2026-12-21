#!/usr/bin/env python3
"""Deterministic ossim workload generator."""

import argparse
import random
import sys


def positive_int(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def nonnegative_int(text):
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return value


def probability(text):
    value = float(text)
    if not (0.0 <= value <= 1.0):
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Generate a deterministic ossim workload."
    )
    parser.add_argument("--seed", type=int, default=1,
                        help="random seed (default: 1)")
    parser.add_argument("--processes", type=positive_int, default=4,
                        help="number of processes (default: 4)")
    parser.add_argument("--min-burst", type=positive_int, default=1,
                        help="minimum CPU burst length in ticks (default: 1)")
    parser.add_argument("--max-burst", type=positive_int, default=8,
                        help="maximum CPU burst length in ticks (default: 8)")
    parser.add_argument("--bursts", type=positive_int, default=3,
                        help="CPU bursts per process (default: 3)")
    parser.add_argument("--io-prob", type=probability, default=0.3,
                        help="probability of an io op between bursts (default: 0.3)")
    parser.add_argument("--min-io", type=positive_int, default=1,
                        help="minimum io duration in ticks (default: 1)")
    parser.add_argument("--max-io", type=positive_int, default=4,
                        help="maximum io duration in ticks (default: 4)")
    parser.add_argument("--pages", type=positive_int, default=8,
                        help="virtual pages per process (default: 8)")
    parser.add_argument("--locality", type=probability, default=0.8,
                        help="probability of a page reference inside the working set (default: 0.8)")
    parser.add_argument("--window", type=positive_int, default=3,
                        help="working-set window in pages (default: 3)")
    parser.add_argument("--disk-prob", type=probability, default=0.2,
                        help="probability of a disk op between bursts (default: 0.2)")
    parser.add_argument("--disk-pattern", choices=("random", "sequential", "localized"),
                        default="random",
                        help="disk request pattern (default: random)")
    parser.add_argument("--disk-zone", type=positive_int, default=20,
                        help="zone width for sequential/localized disk patterns (default: 20)")
    parser.add_argument("--cylinders", type=positive_int, default=200,
                        help="number of disk cylinders, 0..N-1 (default: 200)")
    parser.add_argument("--arrival-spread", type=nonnegative_int, default=5,
                        help="arrival times are uniform in 0..N (default: 5)")
    parser.add_argument("-o", "--output", default=None,
                        help="output file (default: stdout)")
    args = parser.parse_args(argv)

    if args.min_burst > args.max_burst:
        parser.error("--min-burst must be <= --max-burst")
    if args.min_io > args.max_io:
        parser.error("--min-io must be <= --max-io")
    if args.max_burst > 512:
        parser.error("--max-burst must be <= 512 (MAX_REFS)")
    if args.processes > 64:
        parser.error("--processes must be <= 64 (MAX_PROCS)")
    if args.bursts > 43:
        parser.error("--bursts must be <= 43 (MAX_OPS limit with io and disk between bursts)")
    if args.pages > 1024:
        parser.error("--pages must be <= 1024 (MAX_PAGES)")
    if args.window > args.pages:
        parser.error("--window must be <= --pages")
    if args.disk_zone > args.cylinders:
        parser.error("--disk-zone must be <= --cylinders")
    return args


def make_disk_cylinder(rng, args, state):
    if args.disk_pattern == "random":
        return rng.randrange(args.cylinders)
    if args.disk_pattern == "sequential":
        if "sequential_cursor" not in state:
            state["sequential_cursor"] = rng.randrange(args.cylinders)
        cylinder = state["sequential_cursor"]
        state["sequential_cursor"] = (cylinder + 1) % args.cylinders
        return cylinder
    if "zone_start" not in state:
        zone = min(args.disk_zone, args.cylinders)
        max_start = max(0, args.cylinders - zone)
        state["zone_start"] = rng.randint(0, max_start)
    zone = min(args.disk_zone, args.cylinders)
    return state["zone_start"] + rng.randrange(zone)


def make_refs(rng, args, state, length):
    if "base" not in state:
        state["base"] = rng.randrange(args.pages)
    refs = []
    for _ in range(length):
        if rng.random() < 0.25:
            state["base"] = rng.randrange(args.pages)
        if rng.random() < args.locality:
            if refs and rng.random() < 0.5:
                page = refs[-1]
            else:
                offset = rng.randrange(args.window)
                page = (state["base"] + offset) % args.pages
        else:
            page = rng.randrange(args.pages)
        refs.append(page)
    return refs


def generate(args):
    rng = random.Random(args.seed)
    lines = [
        "# Generated by gen/gen.py",
        (f"# seed={args.seed} processes={args.processes} "
         f"min_burst={args.min_burst} max_burst={args.max_burst} bursts={args.bursts} "
         f"io_prob={args.io_prob:.3f} min_io={args.min_io} max_io={args.max_io}"),
        (f"# pages={args.pages} locality={args.locality:.3f} window={args.window} "
         f"disk_prob={args.disk_prob:.3f} disk_pattern={args.disk_pattern} "
         f"disk_zone={args.disk_zone} cylinders={args.cylinders} "
         f"arrival_spread={args.arrival_spread}"),
    ]

    for pid in range(1, args.processes + 1):
        arrival = rng.randint(0, args.arrival_spread)
        lines.append(f"process P{pid} arrive={arrival} pages={args.pages}")
        ref_state = {}
        disk_state = {}
        for burst_idx in range(args.bursts):
            length = rng.randint(args.min_burst, args.max_burst)
            refs = make_refs(rng, args, ref_state, length)
            ref_text = ",".join(str(p) for p in refs)
            lines.append(f"    cpu {length} refs={ref_text}")

            if burst_idx + 1 < args.bursts:
                if rng.random() < args.io_prob:
                    lines.append(f"    io {rng.randint(args.min_io, args.max_io)}")
                if rng.random() < args.disk_prob:
                    cylinder = make_disk_cylinder(rng, args, disk_state)
                    lines.append(f"    disk {cylinder}")
        lines.append("end")
        lines.append("")

    return "\n".join(lines)


def main(argv=None):
    args = parse_args(argv)
    text = generate(args)
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
