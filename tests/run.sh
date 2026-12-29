#!/bin/sh
# Tests against hand-computed textbook numbers. Extend this file as you
# implement policies (e.g. SJF/SRTF/PRIO/MLFQ on arrivals.txt, your own
# paging and disk workloads).
#
# A check whose command stops with "not implemented yet" prints SKIP: the
# expected value is already here, waiting for your implementation. Every SKIP
# must have become PASS by the deadline of its checkpoint.
BIN=./ossim
fail=0; pass=0; skip=0

check() {   # check <description> <command> <expected-word>
    out=$($2 2>&1) || true
    if echo "$out" | grep -q "not implemented yet"; then
        echo "SKIP  $1"; skip=$((skip + 1))
    elif echo "$out" | grep -qw -- "$3"; then
        echo "PASS  $1"; pass=$((pass + 1))
    else
        echo "FAIL  $1"; echo "      expected: $3"; echo "$out" | sed 's/^/      /'; fail=1
    fi
}

# --- reference policies (must pass from day one) --------------------------
check "FCFS textbook example: avg waiting 17.00" \
      "$BIN workloads/basic.txt --sched fcfs --no-paging" "avg_waiting=17.00"

check "RR q=4 textbook example: avg waiting 5.67" \
      "$BIN workloads/basic.txt --sched rr --quantum 4 --no-paging" "avg_waiting=5.67"

check "RR q=4: context switches = 4 (P1,P2,P3,P1)" \
      "$BIN workloads/basic.txt --sched rr --quantum 4 --no-paging" "context_switches=4"

check "Paging: P1 alone, FIFO, 3 frames -> 15 faults (textbook Sec. 10.4.2)" \
      "$BIN workloads/paging_p1.txt --frames 3 --replace fifo" "page_faults=15"

check "Disk: FCFS, head 53 -> 640 cylinders (textbook Sec. 11.2.1)" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --disk fcfs" "head_movement=640"

check "Producer/consumer completes" \
      "$BIN workloads/producer_consumer.txt --sched rr --quantum 2 --no-paging" "finished=2/2"

check "Deadlock workload without detection: A and B stall, C finishes" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --max-ticks 60 --no-paging" "finished=1/3"

check "Mixed workload finishes" \
      "$BIN workloads/mixed.txt --sched rr --quantum 3 --frames 6" "finished=4/4"

check "Mixed workload finishes with 1 frame (faults wait for a frame)" \
      "$BIN workloads/mixed.txt --sched rr --quantum 3 --frames 1" "finished=4/4"

# --- checkpoint 1 ----------------------------------------------------------
check "Deadlock detection reports A and B (pids 1 2)" \
      "$BIN workloads/deadlock.txt --sched rr --quantum 2 --deadlock-every 5 --max-ticks 60 --no-paging" "pids: 1 2"

for s in sjf srtf prio mlfq; do
    check "Producer/consumer completes under $s" \
          "$BIN workloads/producer_consumer.txt --sched $s --quantum 2 --no-paging" "finished=2/2"
done

# Hand-computed checks on workloads/arrivals.txt
check "Arrivals FCFS avg_waiting=14.83" \
      "$BIN workloads/arrivals.txt --sched fcfs --no-paging" "avg_waiting=14.83"
check "Arrivals RR q=2 avg_waiting=18.33" \
      "$BIN workloads/arrivals.txt --sched rr --quantum 2 --no-paging" "avg_waiting=18.33"
check "Arrivals SJF avg_waiting=10.00" \
      "$BIN workloads/arrivals.txt --sched sjf --no-paging" "avg_waiting=10.00"
check "Arrivals SRTF avg_waiting=9.83" \
      "$BIN workloads/arrivals.txt --sched srtf --no-paging" "avg_waiting=9.83"
check "Arrivals PRIO avg_waiting=12.67" \
      "$BIN workloads/arrivals.txt --sched prio --quantum 2 --no-paging" "avg_waiting=12.67"
check "Arrivals MLFQ q=2 avg_waiting=16.17" \
      "$BIN workloads/arrivals.txt --sched mlfq --quantum 2 --no-paging" "avg_waiting=16.17"

# --- checkpoint 2 ----------------------------------------------------------
check "Paging: LRU, 3 frames -> 12 faults (textbook Sec. 10.4.4)" \
      "$BIN workloads/paging_p1.txt --frames 3 --replace lru" "page_faults=12"
check "Paging: Clock, 4 frames -> 10 faults (hand-computed, Appendix A)" \
      "$BIN workloads/paging_clock.txt --frames 4 --replace clock" "page_faults=10"

check "Disk: SSTF, head 53 -> 236" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --disk sstf" "head_movement=236"
check "Disk: SCAN moving down, head 53 -> 236" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction down --disk scan" "head_movement=236"
check "Disk: C-LOOK moving up, head 53 -> 322" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction up --disk clook" "head_movement=322"
check "Disk: C-SCAN moving up, head 53 -> 382" \
      "$BIN workloads/disk_textbook.txt --no-paging --head 53 --direction up --disk cscan" "head_movement=382"

check "Disk busy: SSTF head 0 up -> 300" \
      "$BIN workloads/disk_busy.txt --no-paging --head 0 --direction up --disk sstf" "head_movement=300"
check "Disk busy: SCAN head 0 up -> 378 (via edge 199)" \
      "$BIN workloads/disk_busy.txt --no-paging --head 0 --direction up --disk scan" "head_movement=378"
check "Disk busy: C-LOOK head 0 up -> 420" \
      "$BIN workloads/disk_busy.txt --no-paging --head 0 --direction up --disk clook" "head_movement=420"

# --- theme 1: working set and load control ---------------------------------
WS="$BIN workloads/working_set.txt --working-set 10 --trace"
check "Working set: window 10, after ref 10 -> {1,2,5,6,7} (textbook)" \
      "$WS" "P1 ref 10 page 1: WS={1,2,5,6,7} size=5"
check "Working set: window 10, after ref 26 -> {3,4} (textbook)" \
      "$WS" "P1 ref 26 page 4: WS={3,4} size=2"

LC="$BIN workloads/load_control.txt --working-set 2 --frames 3 --replace lru --seek-cost 0 --trace"
check "Load control: 2+2 pages > 3 frames, A suspended at t=6 (hand-computed)" \
      "$LC" "\[t= *6\] P1 (A) READY -> SUSPENDED"
check "Load control: A resumed at t=10 when B exits (hand-computed)" \
      "$LC" "\[t= *10\] P1 (A) SUSPENDED -> READY"
check "Load control: 6 page faults (hand-computed)" "$LC" "page_faults=6"
check "Load control: finishes in 18 ticks (hand-computed)" "$LC" "ticks=18 finished=2/2"

# 2+2 pages fit exactly in 4 frames, so nobody is suspended: 4 faults, not 6.
check "Load control: exact fit in 4 frames, no suspension -> 4 faults (hand-computed)" \
      "$BIN workloads/load_control.txt --working-set 2 --frames 4 --replace lru --seek-cost 0" "page_faults=4"

# A is suspended while it holds the lock that B needs. It must be resumed.
LK="$BIN workloads/lock_control.txt --working-set 2 --frames 3 --replace lru --seek-cost 0 --max-ticks 1000 --trace"
check "Load control: lock holder A resumed at t=11 when all are stuck (hand-computed)" \
      "$LK" "\[t= *11\] P1 (A) SUSPENDED -> READY"
check "Load control: lock workload finishes in 20 ticks (hand-computed)" \
      "$LK" "ticks=20 finished=2/2"
check "Load control: lock workload has 7 page faults (hand-computed)" "$LK" "page_faults=7"

# Without paging nobody is suspended: RR q=2 runs A B A B A B.
check "Load control: off with --no-paging -> 6 context switches (hand-computed)" \
      "$BIN workloads/load_control.txt --sched rr --quantum 2 --working-set 2 --frames 3 --no-paging" "context_switches=6"

GEN_TMP=${TMPDIR:-/tmp}/ossim_gen_test_$$
mkdir -p "$GEN_TMP"
trap 'rm -rf "$GEN_TMP"' 0

check_shell() {
    desc=$1; cmd=$2; word=$3
    out=$(sh -c "$cmd" 2>&1) || true
    if echo "$out" | grep -qw -- "$word"; then
        echo "PASS  $desc"; pass=$((pass + 1))
    else
        echo "FAIL  $desc"
        echo "      expected: $word"
        echo "$out" | sed 's/^/      /'
        fail=1
    fi
}

check_shell "Generator: same seed produces identical file" \
    "python3 gen/gen.py --seed 42 --processes 4 --output '$GEN_TMP/a.txt' && python3 gen/gen.py --seed 42 --processes 4 --output '$GEN_TMP/b.txt' && cmp -s '$GEN_TMP/a.txt' '$GEN_TMP/b.txt' && echo identical" \
    "identical"

check_shell "Generator: different seeds produce different output" \
    "python3 gen/gen.py --seed 1 --processes 4 --output '$GEN_TMP/c.txt' && python3 gen/gen.py --seed 2 --processes 4 --output '$GEN_TMP/d.txt' && ! cmp -s '$GEN_TMP/c.txt' '$GEN_TMP/d.txt' && echo different" \
    "different"

check_shell "Generator: generated workload finishes 4/4 (seed 42)" \
    "python3 gen/gen.py --seed 42 --processes 4 --output '$GEN_TMP/e.txt' && '$BIN' '$GEN_TMP/e.txt' --sched rr --quantum 2 --frames 8" \
    "finished=4/4"

check "Generated sample workloads/gen/seed1.txt finishes 4/4" \
      "$BIN workloads/gen/seed1.txt --sched rr --quantum 2 --frames 8" "finished=4/4"

gen_ok=1
seed=1
while [ "$seed" -le 100 ]; do
    if ! python3 gen/gen.py --seed "$seed" --processes 4 --output "$GEN_TMP/s$seed.txt" 2>/dev/null; then
        echo "      generator failed for seed $seed"
        gen_ok=0
        break
    fi
    out=$("$BIN" "$GEN_TMP/s$seed.txt" --sched rr --quantum 2 --frames 8 2>&1) || true
    if ! echo "$out" | grep -qw "finished=4/4"; then
        echo "      generated workload did not finish for seed $seed"
        echo "$out" | sed 's/^/      /'
        gen_ok=0
        break
    fi
    seed=$((seed + 1))
done
if [ "$gen_ok" -eq 1 ]; then
    echo "PASS  Generator: 100 seeds, every process finishes"
    pass=$((pass + 1))
else
    echo "FAIL  Generator: 100 seeds, every process finishes"
    fail=1
fi

echo "---"
echo "$pass passed, $skip skipped (not implemented yet), $([ $fail = 0 ] && echo 0 || echo some) failed"
exit $fail
