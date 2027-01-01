#!/bin/bash
# stability10.sh - 10 dk kararlilik + jitter olcumu (LinuxCNC OP, native r8169)
# Her saniye cycle-count orneklenir; aralik basina Hz hesaplanir.
OUT=/tmp/stability30.txt
H="halcmd -s"
g() { $H show pin "$1" 2>/dev/null | awk '{print $4}'; }

echo "=== STABILITY 30 dk BASLANGIC $(date '+%Y-%m-%d %H:%M:%S') ===" > $OUT
echo "op-state=$(g liteec.op-state) wkc=$(g liteec.wkc) connected=$(g liteec.connected) error=$(g liteec.error)" >> $OUT
echo "--- master T0 ---" >> $OUT
echo REDACTED | sudo -S ethercat master 2>/dev/null | grep -E 'Phase|Active|Slaves|Tx frames|Rx frames|Lost frames|Tx errors|Loss rate|Frame loss' >> $OUT

prev=$(g liteec.cycle-count)
t0=$(date +%s.%N)
echo "t_sec,cycle_count,delta,hz,op_state" >> $OUT

for i in $(seq 1 1800); do
    sleep 1
    cur=$(g liteec.cycle-count)
    now=$(date +%s.%N)
    dt=$(python3 -c "print(round($now-$t0,3))")
    d=$((cur - prev))
    hz=$(python3 -c "print(round($d/($now-$t0),2))" 2>/dev/null)
    op=$(g liteec.op-state)
    echo "$dt,$cur,$d,$hz,$op" >> $OUT
    prev=$cur
    t0=$now
done

echo "--- master T1 ---" >> $OUT
echo REDACTED | sudo -S ethercat master 2>/dev/null | grep -E 'Phase|Active|Slaves|Tx frames|Rx frames|Lost frames|Tx errors|Loss rate|Frame loss' >> $OUT
echo "=== BITTI $(date '+%Y-%m-%d %H:%M:%S') ===" >> $OUT
echo "op-state=$(g liteec.op-state) wkc=$(g liteec.wkc) error=$(g liteec.error)" >> $OUT
