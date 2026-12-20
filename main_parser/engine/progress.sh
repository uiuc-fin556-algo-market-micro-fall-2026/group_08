#!/bin/bash
# progress.sh - how far the CME pipeline is: % of every day being parsed, days done / failed / left. Counts only.
#   bash engine/progress.sh               (once)
#   watch -n 60 bash engine/progress.sh   (refresh every minute; Ctrl+C to stop watching)
W=/student_work/$USER
n=$(pgrep -u "$USER" -f 'pipeline_parse_and_upload.py worker' | wc -l)
[ "$n" -gt 0 ] && echo "pipeline: running, $n worker(s)" || { pgrep -u "$USER" -f pipeline_parse_and_upload.py >/dev/null \
  && echo "pipeline: running (single)" || echo "pipeline: NOT running"; }
for P in $(pgrep -u "$USER" -x mdp3_fast3); do
  D=$(tr '\0' ' ' < /proc/$P/cmdline | grep -o '\.p_2025[0-9]*' | head -1 | cut -c4-)
  cur=$(for fd in /proc/$P/fd/*; do readlink "$fd"; done 2>/dev/null | grep 'pcap.zst' | sort | head -1 | xargs -r basename)
  ls -l "/db_pcaps/glbx_pcaps/$D" | awk -v c="$cur" -v d="$D" -v e="$(ps -o etime= -p "$P" | tr -d ' ')" 'NR>1{t+=$5; if ($NF < c) x+=$5}
    END{printf "  %s: %3.0f%% (%.0f of %.0f GB), running %s\n", d, 100*x/t, x/1e9, t/1e9, e}'
done
pgrep -u "$USER" -x mdp3_fast3 >/dev/null || echo "  no parser running (uploading, between days, or stopped)"
echo "done (uploaded to Box): $(grep -c . "$W/cme_box_done.txt" 2>/dev/null) -> $(sort "$W/cme_box_done.txt" 2>/dev/null | tr '\n' ' ')"
[ -s "$W/cme_box_failed.txt" ] && echo "FAILED: $(tr '\n' ' ' < "$W/cme_box_failed.txt")"
[ -f "$W/cme_claims/STOP" ] && echo "STOP flag set by: $(cat "$W/cme_claims/STOP")"
grep -E 'STOP' "$W/pipeline.log" | tail -1 | cut -c1-140
