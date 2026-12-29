#!/usr/bin/env python3
"""
Theme experiment: does working-set load control stop thrashing?

    python experiments/theme_experiment.py          (build ossim first)

Runs the same generated workloads with load control off and on, and writes
results.md and three charts next to this file. Every number is the average of
10 workloads (seeds 1-10), so the results are the same every time.
The charts need matplotlib; without it only the tables are written.

  1. Number of processes, fixed memory: where does thrashing start?
  2. Number of frames, 8 processes: when does load control help?
  3. Window size, fixed memory: how should the window be chosen?
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SEEDS = range(1, 11)
FRAMES = 24          # experiments 1 and 3
PROCS = 8            # experiments 2 and 3
WINDOW = 10          # experiments 1 and 2, as in the textbook example
WORKLOAD = ["--pages", "12", "--locality", "0.95", "--window", "3",
            "--bursts", "4", "--min-burst", "30", "--max-burst", "60",
            "--io-prob", "0.1", "--disk-prob", "0"]
OSSIM = ["--sched", "rr", "--quantum", "4", "--replace", "lru",
         "--max-ticks", "300000", "--trace"]


def find_binary():
    found = [p for p in (ROOT / "ossim", ROOT / "ossim.exe") if p.is_file()]
    if sys.platform != "win32":
        found = [p for p in found if p.suffix != ".exe"]
    if not found:
        sys.exit("ossim not found: build it first")
    binary = max(found, key=lambda p: p.stat().st_mtime)
    sources = list((ROOT / "src").glob("*.c")) + list((ROOT / "include").glob("*.h"))
    if any(s.stat().st_mtime > binary.stat().st_mtime for s in sources):
        sys.exit(f"{binary.name} is older than the source code: build it again first")
    return str(binary)


def generate(folder, seed, procs):
    path = Path(folder) / f"s{seed}_p{procs}.txt"
    subprocess.run([sys.executable, str(ROOT / "gen" / "gen.py"), "--seed", str(seed),
                    "--processes", str(procs), "--output", str(path)] + WORKLOAD, check=True)
    return path


def run(binary, path, frames, window):
    out = subprocess.run([binary, str(path), "--frames", str(frames),
                          "--working-set", str(window)] + OSSIM,
                         capture_output=True, text=True, check=True).stdout

    def value(name):
        return float(re.search(rf"\b{name}=([\d.]+)", out).group(1))

    done, total = re.search(r"finished=(\d+)/(\d+)", out).groups()
    if done != total:
        sys.exit(f"{path.name} frames={frames} window={window}: only {done}/{total} finished")
    return {"util": value("utilization"), "faults": value("page_faults"),
            "turnaround": value("avg_turnaround"), "ticks": value("ticks"),
            "suspends": out.count("-> SUSPENDED")}


def table(title, first, rows):
    lines = [f"## {title}", "",
             f"| {first} | Load control | CPU use | Page faults | Avg turnaround | Total ticks | Suspensions |",
             "|---:|---|---:|---:|---:|---:|---:|"]
    for x, window, r in rows:
        control = f"window {window}" if window else "off"
        lines.append(f"| {x} | {control} | {r['util']:.1f}% | {r['faults']:.0f} | "
                     f"{r['turnaround']:.0f} | {r['ticks']:.0f} | {r['suspends']:.1f} |")
    return "\n".join(lines) + "\n"


def charts(exp1, exp2, exp3):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed: tables only")
        return
    off, on, ink, soft, grid = "#f47230", "#257de0", "#191919", "#666666", "#e5e5e5"
    plt.rcParams.update({"font.size": 14, "text.color": ink, "axes.labelcolor": soft,
                         "xtick.color": soft, "ytick.color": soft, "axes.edgecolor": grid})

    def start(title, xlabel, ylabel):
        fig, ax = plt.subplots(figsize=(10, 5.6), dpi=160)
        ax.set_title(title, loc="left", fontsize=17, fontweight="bold", pad=16)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", color=grid, linewidth=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        return fig, ax

    def lines(ax, rows, key):
        for window, colour, name, style in ((0, off, "Load control off", "--"),
                                            (WINDOW, on, f"Load control on (window {WINDOW})", "-")):
            pts = [(x, r[key]) for x, w, r in rows if w == window]
            ax.plot(*zip(*pts), color=colour, linestyle=style, linewidth=2.5,
                    marker="o", markersize=9, markeredgecolor="white",
                    markeredgewidth=1.5, label=name)
        ax.set_xticks([x for x, w, _ in rows if w == 0])
        ax.set_ylim(bottom=0)
        ax.legend(frameon=False)

    fig, ax = start("CPU use as more processes share the same memory",
                    f"Number of processes ({FRAMES} frames)", "CPU utilization (%)")
    lines(ax, exp1, "util")
    fig.tight_layout()
    fig.savefig(HERE / "1_processes.png")

    fig, ax = start("Page faults as memory grows",
                    f"Number of frames ({PROCS} processes)", "Page faults")
    lines(ax, exp2, "faults")
    fig.tight_layout()
    fig.savefig(HERE / "2_frames.png")

    fig, ax = start("The window size matters",
                    f"Window (references), {PROCS} processes, {FRAMES} frames",
                    "Average turnaround (ticks)")
    names = [str(w) if w else "off" for _, w, _ in exp3]
    values = [r["turnaround"] for _, _, r in exp3]
    bars = ax.bar(names, values, width=0.4, color=[on if w else off for _, w, _ in exp3])
    ax.bar_label(bars, fmt="%.0f", padding=4, color=ink)
    fig.tight_layout()
    fig.savefig(HERE / "3_window.png")


def main():
    binary = find_binary()
    counts = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16]
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        def average(procs, frames, window):
            runs = list(pool.map(lambda s: run(binary, paths[s, procs], frames, window), SEEDS))
            return {k: mean(r[k] for r in runs) for k in runs[0]}

        keys = [(s, p) for p in counts for s in SEEDS]
        paths = dict(zip(keys, pool.map(lambda k: generate(folder, *k), keys)))
        exp1 = [(p, w, average(p, FRAMES, w)) for p in counts for w in (0, WINDOW)]
        exp2 = [(f, w, average(PROCS, f, w))
                for f in (8, 16, 24, 32, 40, 48, 64, 80, 96) for w in (0, WINDOW)]
        exp3 = [(w, w, average(PROCS, FRAMES, w)) for w in (0, 2, 5, 10, 20, 40, 80)]

    text = "# Theme experiment results\n\nAverages over 10 generated workloads (seeds 1-10).\n\n"
    text += "\n".join([
        table(f"1. Number of processes ({FRAMES} frames)", "Processes", exp1),
        table(f"2. Number of frames ({PROCS} processes)", "Frames", exp2),
        table(f"3. Window size ({PROCS} processes, {FRAMES} frames)", "Window", exp3)])
    (HERE / "results.md").write_text(text, encoding="utf-8")
    print(text)
    charts(exp1, exp2, exp3)


if __name__ == "__main__":
    main()
