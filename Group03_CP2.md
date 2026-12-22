# Group Project: Progress Report 2

## Group 3 Information

### Members
- Bui Tuan Kien (V202401398)
- Kim Vladimir (V202401663)
- Mai Tung Duong (V202401697)

### GitHub repo
https://github.com/GudSt0nks/OSSim-Group-Project

Commit: 2be171c

---

## Abstract

In Checkpoint 2 we added LRU and Clock page replacement in `src/mem.c`, SSTF, SCAN and C-LOOK disk scheduling in `src/disk.c`, a deterministic workload generator in `gen/gen.py`, and checks for each new feature. We also kept C-SCAN as an extra disk scheduler. `make test` passes 34 checks with 0 skipped and 0 failed, and all required Checkpoint 2 features work. The chosen theme is working set and load control, planned for Weeks 13 to 15.

---

## 1. Introduction

Checkpoint 2 covers page replacement, disk scheduling and the workload generator. We completed part (a) in `src/mem.c`, part (b) in `src/disk.c` and part (c) in `gen/gen.py`.

All Checkpoint 1 features remain in place: SJF, SRTF, PRIO, MLFQ and deadlock detection still pass their checks. No Checkpoint 1 rule was changed. The merged disk code also contained a duplicate `all[]` and `disk_select_sched()` definition that prevented compilation; we removed the duplicate and kept one scheduler table for `fcfs`, `sstf`, `scan`, `cscan` and `clook`.

---

## 2. Design and implementation

### 2.1 Page replacement

- **LRU (`src/mem.c`)**: `lru_victim()` scans the frames and picks the one with the smallest `last_used` among frames with `used && !loading`. `mem_access()` updates `last_used` on every hit, and `mem_install()` sets it when a page is installed, so recently used pages have larger timestamps. If two frames have the same timestamp, the first one in frame order wins because the comparison uses `<`.
- **Clock (`src/mem.c`)**: `clock_hand` is a file-scope index that starts at frame 0 in `clock_init()`. `clock_victim()` treats the hand as the next frame to inspect. For each step it advances the hand by one frame, skips free or loading frames, clears `referenced` on a referenced page and moves on, and returns the first frame with `referenced == false`. The loop is bounded by `2 * nframes` steps.
- **Reference bit**: `mem_access()` sets `frames[f].referenced = true` on a hit, and `clock_on_hit()` also keeps the policy rule explicit. `mem_install()` sets the bit to true when a page is installed, and `clock_on_install()` sets it again for the Clock policy.
- **Loading frames**: Neither LRU nor Clock considers a frame with `loading == true` as a victim. If every frame is loading, the kernel itself parks the faulting process in `frame_waiters` before calling `mem_access()`, and wakes it to retry the reference when a frame becomes usable. `mem_init()` clears the frame table, and `mem_release()` frees a process's frames on exit.

### 2.2 Disk scheduling

`disk_kick()` calls `disk_sched->pick(pending, npending, head, &direction, via)`. The returned index selects the request; `via[0]` and `via[1]` optionally describe travel before reaching it. Head movement is counted as `head -> via[0] -> via[1] -> cylinder`, and service time is `ceil(moved * seek_cost / seek_speed) + transfer_cost`, with a minimum of one tick.

- **SSTF (`sstf_pick`)**: chooses the request with the smallest `|cylinder - head|`. Ties are broken randomly: as the loop finds another request at the same minimum distance, it increments `ties` and replaces the current choice with probability `1 / ties` using `rand() % ties == 0`. This is randomized reservoir sampling among all tied requests. SSTF can starve requests at distant cylinders if closer requests keep arriving.
- **SCAN (`scan_pick`)**: first looks for the closest pending request in the current direction, including a request at the current head. If none is ahead, it writes the edge (`cylinders - 1` when moving up, `0` when moving down) into `via[0]`, reverses `direction`, and chooses the request nearest to that edge. The edge trip is therefore counted in `head_movement`.
- **C-LOOK (`clook_pick`)**: chooses the closest request in the current direction. If none is ahead, it wraps directly to the lowest pending cylinder when moving up, or the highest pending cylinder when moving down. It does not travel to a disk edge, so `via` stays unused and `direction` is unchanged.
- **C-SCAN (extra)**: `cscan_pick()` goes to the edge in the current direction in `via[0]`, then to the opposite edge in `via[1]`, and chooses the pending request closest to the opposite edge. Direction is not reversed after the wrap. C-SCAN is not required by Checkpoint 2, but it is implemented and checked.

`disk_kick()` validates the returned index and edge values, removes the chosen request from `pending`, updates `head`, `disk_total_movement` and `disk_wait_total`, and schedules `EV_DISK_DONE`.

### 2.3 Workload generator

The generator is written in Python 3 using only the standard library. The command is:

```sh
python3 gen/gen.py --seed 1 --processes 4 -o workloads/gen/seed1.txt
```

The options and defaults are:

| Option | Default | Meaning |
|---|---|---|
| `--seed` | `1` | Random seed |
| `--processes` | `4` | Number of processes |
| `--min-burst` | `1` | Minimum CPU burst length in ticks |
| `--max-burst` | `8` | Maximum CPU burst length in ticks |
| `--bursts` | `3` | CPU bursts per process |
| `--io-prob` | `0.3` | Probability of an `io` op between bursts |
| `--min-io` | `1` | Minimum I/O duration in ticks |
| `--max-io` | `4` | Maximum I/O duration in ticks |
| `--pages` | `8` | Virtual pages per process |
| `--locality` | `0.8` | Probability of a local page reference |
| `--window` | `3` | Working-set window for local references |
| `--disk-prob` | `0.2` | Probability of a `disk` op between bursts |
| `--disk-pattern` | `random` | `random`, `sequential` or `localized` |
| `--disk-zone` | `20` | Zone width for `localized` disk requests |
| `--cylinders` | `200` | Number of cylinders, `0..N-1` |
| `--arrival-spread` | `5` | Arrival times are uniform in `0..N` |
| `-o`, `--output` | stdout | Output file |

- **Structure**: each process has an arrival time from `0..arrival-spread`, then `bursts` CPU operations with `refs=` lists. Between consecutive bursts, an `io` op is added with probability `io_prob` and a `disk` op with probability `disk_prob`. No I/O or disk op is added after the last burst.
- **Locality of page references**: each process keeps a `base` page. Before each reference there is a 25% chance to choose a new `base` uniformly. With probability `locality`, a reference repeats the previous page with 50% probability, otherwise it uses `(base + randrange(window)) % pages`. With probability `1 - locality`, it chooses a page uniformly in `0..pages-1`. Each `cpu` op records one reference per tick.
- **Disk patterns**: `random` chooses a cylinder uniformly in `0..cylinders-1`. `sequential` keeps a per-process cursor with a random starting cylinder and advances it by one modulo `cylinders` for each request. `localized` chooses one random zone start per process in `0..cylinders-disk_zone` and samples uniformly inside that zone.
- **Determinism**: all randomness comes from `random.Random(args.seed)`, and files are written with `\n` line endings. The same seed and options always produce the same file. The file header records the main options.
- **Validation**: the generator rejects invalid ranges, including `min > max`, probabilities outside `[0, 1]`, `max_burst > 512` (`MAX_REFS`), `processes > 64` (`MAX_PROCS`), `pages > 1024` (`MAX_PAGES`), `window > pages`, `disk_zone > cylinders`, and `bursts > 43`. The burst limit keeps each process within `MAX_OPS = 128`, since each burst can add up to two extra operations between bursts.

### 2.4 Choices

| Rule | Choice | Location |
|---|---|---|
| LRU tie on equal `last_used` | Lower frame index wins | `lru_victim()` |
| Clock hand start | Frame 0 | `clock_init()` |
| Clock reference bit on hit | Set to true | `mem_access()`, `clock_on_hit()` |
| Clock reference bit on load | Set to true | `mem_install()`, `clock_on_install()` |
| Loading or free frame as victim | Never chosen; only `used && !loading` frames are considered | LRU, Clock |
| Clock search when all frames are loading | Kernel waits in `frame_waiters` before calling `mem_access()` | `src/kernel.c` |
| SSTF tie between equal distances | Random selection among tied requests with `rand() % ties == 0` | `sstf_pick()` |
| SCAN request at the current head | Counted as in the current direction | `scan_pick()` |
| SCAN edge and direction | Edge `cylinders-1` up or `0` down in `via[0]`; direction reverses | `scan_pick()` |
| C-LOOK wrap | Direct jump to lowest pending when up or highest when down; no edge travel | `clook_pick()` |
| C-SCAN wrap (extra) | Go to edge in current direction, then opposite edge using `via[0]` and `via[1]`; direction unchanged | `cscan_pick()` |
| Generator locality | 25% new base; local reference is 50% repeat last page and 50% offset in `window`; otherwise uniform | `make_refs()` |
| Generator disk state | Sequential cursor and localized zone are kept separately per process | `generate()` |
| Generator burst limit | `--bursts <= 43` to respect `MAX_OPS = 128` with I/O and disk ops | `parse_args()` |

---

## 3. Validation

Every expected value below was computed by hand or taken from the textbook before running `ossim`. The cases are also checks in `tests/run.sh`.

### 3.1 Page replacement

- `workloads/paging_p1.txt` with 3 frames gives 15 faults under FIFO (textbook Sec. 10.4.2) and 12 faults under LRU (textbook Sec. 10.4.4). Both match `ossim`.
- Our Clock case is `workloads/paging_clock.txt` with the reference string `0,1,2,3,0,1,4,0,1,2,3,4` and 4 frames. We computed 10 faults and 6 evictions by hand; the frame, reference bit and hand trace is in Appendix A. `ossim` reports `page_faults=10 evictions=6`.

### 3.2 Disk scheduling

`workloads/disk_textbook.txt` has the eight requests `98, 183, 37, 122, 14, 124, 65, 67` queued at `t=0`. With `--head 53`, the textbook values match `ossim`:

| Scheduler | Direction | Expected movement | ossim |
|---|---|---:|---:|
| FCFS | up | 640 | 640 |
| SSTF | up | 236 | 236 |
| SCAN | down | 236 | 236 |
| C-LOOK | up | 322 | 322 |
| C-SCAN (extra) | up | 382 | 382 |

Our own busy-disk case is `workloads/disk_busy.txt`. Process A requests cylinder 160 at `t=0`, so its request starts immediately. Processes B, C and D request 20, 80 and 140 at `t=1`, while the disk is still serving A. The expected service orders and movements are:

| Scheduler | Service order | Movement calculation | Expected | ossim |
|---|---|---|---:|---:|
| SSTF | 160, 140, 80, 20 | 160 + 20 + 60 + 60 | 300 | 300 |
| SCAN (up) | 160, 199 (edge), 140, 80, 20 | 160 + 39 + 59 + 60 + 60 | 378 | 378 |
| C-LOOK (up) | 160, 20, 80, 140 | 160 + 140 + 60 + 60 | 420 | 420 |

### 3.3 Generator

A short generated file from `workloads/gen/seed1.txt` is:

```text
# Generated by gen/gen.py
# seed=1 processes=4 min_burst=1 max_burst=8 bursts=3 io_prob=0.300 min_io=1 max_io=4
# pages=8 locality=0.800 window=3 disk_prob=0.200 disk_pattern=random disk_zone=20 cylinders=200 arrival_spread=5
process P1 arrive=1 pages=8
    cpu 2 refs=0,0
    cpu 1 refs=7
    disk 81
    cpu 1 refs=6
end
```

Generator checks in `tests/run.sh`:

- The same options and seed 42 produce byte-identical files.
- Seeds 1 and 2 produce different files.
- Seed 42 finishes 4/4 processes under `--sched rr --quantum 2 --frames 8`.
- The generated sample `workloads/gen/seed1.txt` finishes 4/4.
- A loop over 100 seeds (`--seed 1` to `--seed 100`) generates each workload and runs it with `--sched rr --quantum 2 --frames 8`; all 100 runs finish 4/4 processes.
- We also checked the generator's upper limits with 64 processes, 43 bursts, 512-tick bursts and 1024 pages; the generated file was accepted by `ossim`.

### 3.4 Test output

| Case | Option | Expected | ossim | Source of the expected value |
|---|---|---:|---:|---|
| `paging_p1.txt`, 3 frames | `--replace fifo` | 15 | 15 | textbook, Sec. 10.4.2 |
| `paging_p1.txt`, 3 frames | `--replace lru` | 12 | 12 | textbook, Sec. 10.4.4 |
| `paging_clock.txt`, 4 frames | `--replace clock` | 10 | 10 | by hand, Appendix A |
| `disk_textbook.txt`, head 53 | `--disk fcfs` | 640 | 640 | textbook, Sec. 11.2.1 |
| `disk_textbook.txt`, head 53 | `--disk sstf` | 236 | 236 | textbook, Sec. 11.2 |
| `disk_textbook.txt`, head 53, down | `--disk scan` | 236 | 236 | textbook, Sec. 11.2 |
| `disk_textbook.txt`, head 53, up | `--disk clook` | 322 | 322 | textbook, Sec. 11.2 |
| `disk_textbook.txt`, head 53, up | `--disk cscan` | 382 | 382 | by hand, extra case |
| `disk_busy.txt`, head 0, up | `--disk sstf` | 300 | 300 | by hand, Appendix A |
| `disk_busy.txt`, head 0, up | `--disk scan` | 378 | 378 | by hand, Appendix A |
| `disk_busy.txt`, head 0, up | `--disk clook` | 420 | 420 | by hand, Appendix A |
| Generator, seed 42 | `--seed 42 --processes 4` | identical files | identical | determinism rule, Sec. 2.3 |
| Generator, seeds 1 and 2 | `--seed 1` and `--seed 2` | different files | different | test design |
| Generator, seed 42 | `--sched rr --quantum 2 --frames 8` | `finished=4/4` | `4/4` | generated workload validity |
| `workloads/gen/seed1.txt` | `--sched rr --quantum 2 --frames 8` | `finished=4/4` | `4/4` | sample workload check |
| Generator, 100 seeds | seeds 1 to 100, `--sched rr --quantum 2 --frames 8` | all finish | all finish | generated workload validity |

The last line of `make test` is:

```text
34 passed, 0 skipped (not implemented yet), 0 failed
```

The first 20 checks from Checkpoint 1 still pass. The full output is in Appendix B.

---

## 4. Status and known problems

- All required Checkpoint 2 features are implemented and pass their checks. There are 34 passing checks, 0 skipped and 0 failed checks.
- SSTF tie-breaking uses an unseeded `rand()`, so a tie between two equally distant requests can resolve differently in separate runs. The check cases avoid ties. SSTF can also starve requests at distant cylinders.
- C-SCAN is an extra scheduler beyond Checkpoint 2. It is implemented and checked, but not required.
- The generator limits `--bursts` to 43 to stay within `MAX_OPS = 128` when both an I/O op and a disk op are inserted between every pair of bursts. Larger values are rejected by argument validation.
- The root-level `disk.c` is an unused upload duplicate; the Makefile compiles only `src/*.c`. `tools/genload.py` is an earlier generator prototype; the submitted generator is `gen/gen.py`.
- Theme 1 (working set and load control) is selected but not implemented yet. It is planned for Weeks 13 to 15.

---

## 5. Theme

- **Theme:** Working set and load control (Theme 1).
- **Command-line option:** `--working-set <window>` enables working-set tracking and load control. For example, `--working-set 10` uses a window of 10 references. Without the option, the simulator behaves as before.
- **Hand-computed check:** we will use the textbook working-set example with window `Delta = 10` and add it to `tests/run.sh`. The check will list the working set after each reference and the suspend or resume decision when the total working set does not fit in the available frames.
- **Experiment question:** does working-set load control stop thrashing?
- **Experiment plan and metrics:** run a locality-heavy generated workload with different frame counts, both with and without `--working-set 10`. Compare `page_faults`, fault rate, `frame_waits`, number of finished processes, throughput, and average turnaround. We expect load control to reduce faults and frame waits when memory is too small for all working sets.

---

## 6. Work split and plan

| Member | Parts written | Commits |
|---|---|---:|
| Mai Tung Duong | Report, part (a) paging | 9 |
| Bui Tuan Kien | Part (b) disk scheduling | 6 |
| Kim Vladimir | Part (c) workload generator | 4 |

### Plan for Weeks 13 to 15

| Week | Tasks |
|---|---|
| 13 | Duong implements `--working-set` tracking and suspend/resume logic and adds the `Delta = 10` hand check. Kien prepares random and localized disk workloads for the disk experiment. Vladimir prepares generated workload seeds and checks the build in WSL. |
| 14 | Duong runs the theme experiment with and without `--working-set 10` across frame counts. Kien runs the disk scheduling experiment comparing head movement and average disk wait for random and localized requests. Vladimir runs a paging and scheduler experiment on generated workloads. |
| 15 | All members review results and the final report. Duong compiles the report and references. Kien prepares the simulator demo. Vladimir prepares the clean submission zip and checks `make` and `make test` from a fresh copy. |

---

## 7. Conclusion

Checkpoint 2 is complete: LRU and Clock page replacement, SSTF, SCAN and C-LOOK disk scheduling, the deterministic workload generator, and all required tests pass. The simulator and generator are ready for the final experiments and the chosen working-set theme in Weeks 13 to 15.

---

## References

- Abraham Silberschatz, Peter B. Galvin and Greg Gagne, *Operating System Concepts*, 10th edition, Wiley, 2018.
- COMP2040 Operating Systems, *Group Project Guide* and *Checkpoint 2* sheet, Canvas, 2026.
- Python 3 documentation, `random` module: https://docs.python.org/3/library/random.html
- Project repository: https://github.com/GudSt0nks/OSSim-Group-Project

---

## Appendix A: Hand traces

### A.1 Clock replacement trace

Workload `workloads/paging_clock.txt`, 4 frames, reference string `0,1,2,3,0,1,4,0,1,2,3,4`. Each frame entry is `page(reference bit)` after the reference, and `-` means an empty frame. The hand is the index of the next frame to inspect.

| Ref | Result | Frame 0 | Frame 1 | Frame 2 | Frame 3 | Hand |
|---:|---|---|---|---|---|---:|
| 0 | fault, free frame 0 | 0(1) | - | - | - | 0 |
| 1 | fault, free frame 1 | 0(1) | 1(1) | - | - | 0 |
| 2 | fault, free frame 2 | 0(1) | 1(1) | 2(1) | - | 0 |
| 3 | fault, free frame 3 | 0(1) | 1(1) | 2(1) | 3(1) | 0 |
| 0 | hit | 0(1) | 1(1) | 2(1) | 3(1) | 0 |
| 1 | hit | 0(1) | 1(1) | 2(1) | 3(1) | 0 |
| 4 | fault, evict page 0 from frame 0 | 4(1) | 1(0) | 2(0) | 3(0) | 1 |
| 0 | fault, evict page 1 from frame 1 | 4(1) | 0(1) | 2(0) | 3(0) | 2 |
| 1 | fault, evict page 2 from frame 2 | 4(1) | 0(1) | 1(1) | 3(0) | 3 |
| 2 | fault, evict page 3 from frame 3 | 4(1) | 0(1) | 1(1) | 2(1) | 0 |
| 3 | fault, evict page 4 from frame 0 | 3(1) | 0(0) | 1(0) | 2(0) | 1 |
| 4 | fault, evict page 0 from frame 1 | 3(1) | 4(1) | 1(0) | 2(0) | 2 |

Total: 10 faults and 6 evictions.

### A.2 Busy disk service order

Workload `workloads/disk_busy.txt`, head 0, direction up. A requests 160 at `t=0` and starts service. B, C and D request 20, 80 and 140 at `t=1`, while A is being served. A's request takes `ceil(160 / 10) + 1 = 17` ticks, so all four requests are considered together when the disk becomes free.

| Scheduler | Service order | Movement | Total |
|---|---|---|---:|
| SSTF | 160, 140, 80, 20 | 160 + 20 + 60 + 60 | 300 |
| SCAN (up) | 160, 199 (edge), 140, 80, 20 | 160 + 39 + 59 + 60 + 60 | 378 |
| C-LOOK (up) | 160, 20, 80, 140 | 160 + 140 + 60 + 60 | 420 |

For SCAN, the edge 199 is counted as `via[0]`; for C-LOOK, the head jumps directly from 160 to 20 without visiting an edge.

---

## Appendix B: Full output of `make test`

```text
sh tests/run.sh
PASS  FCFS textbook example: avg waiting 17.00
PASS  RR q=4 textbook example: avg waiting 5.67
PASS  RR q=4: context switches = 4 (P1,P2,P3,P1)
PASS  Paging: P1 alone, FIFO, 3 frames -> 15 faults (textbook Sec. 10.4.2)
PASS  Disk: FCFS, head 53 -> 640 cylinders (textbook Sec. 11.2.1)
PASS  Producer/consumer completes
PASS  Deadlock workload without detection: A and B stall, C finishes
PASS  Mixed workload finishes
PASS  Mixed workload finishes with 1 frame (faults wait for a frame)
PASS  Deadlock detection reports A and B (pids 1 2)
PASS  Producer/consumer completes under sjf
PASS  Producer/consumer completes under srtf
PASS  Producer/consumer completes under prio
PASS  Producer/consumer completes under mlfq
PASS  Arrivals FCFS avg_waiting=14.83
PASS  Arrivals RR q=2 avg_waiting=18.33
PASS  Arrivals SJF avg_waiting=10.00
PASS  Arrivals SRTF avg_waiting=9.83
PASS  Arrivals PRIO avg_waiting=12.67
PASS  Arrivals MLFQ q=2 avg_waiting=16.17
PASS  Paging: LRU, 3 frames -> 12 faults (textbook Sec. 10.4.4)
PASS  Paging: Clock, 4 frames -> 10 faults (hand-computed, Appendix A)
PASS  Disk: SSTF, head 53 -> 236
PASS  Disk: SCAN moving down, head 53 -> 236
PASS  Disk: C-LOOK moving up, head 53 -> 322
PASS  Disk: C-SCAN moving up, head 53 -> 382
PASS  Disk busy: SSTF head 0 up -> 300
PASS  Disk busy: SCAN head 0 up -> 378 (via edge 199)
PASS  Disk busy: C-LOOK head 0 up -> 420
PASS  Generator: same seed produces identical file
PASS  Generator: different seeds produce different output
PASS  Generator: generated workload finishes 4/4 (seed 42)
PASS  Generated sample workloads/gen/seed1.txt finishes 4/4
PASS  Generator: 100 seeds, every process finishes
---
34 passed, 0 skipped (not implemented yet), 0 failed
```

---

## Appendix C: AI tools used

- AI was used to review the code, help fix the merged disk scheduler compile error, and help check and draft the report text and tables. The group write the code and outputs and is responsible for the submission.
