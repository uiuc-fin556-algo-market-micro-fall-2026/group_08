#!/bin/bash
# bash build_all.sh                      every day that has data (days already built are skipped)
# bash build_all.sh 20250407 20250410    only these days
# STRATEGIES="strategies/mine.py" bash build_all.sh 20250407     choose which strategies to run (default: quote_shield if you have it, else demo_nq_jump)
cd "$(dirname "$0")"; PY="${PYTHON:-python3}"; [ -f strategies/quote_shield.py ] && S0=strategies/quote_shield.py || S0=strategies/demo_nq_jump.py; STRATEGIES="${STRATEGIES:-$S0}"
DAYS="$*"; [ -z "$DAYS" ] && DAYS=$("$PY" -c "from engine import all_days; print(*all_days())")
for d in $DAYS; do
  [ -f "data/day_$d.js" ] || "$PY" build.py "$d"
  for s in $STRATEGIES; do [ -f "signals/${d}__$(basename "$s" .py).csv" ] || "$PY" run_strategy.py "$s" "$d"; done
done
"$PY" picture.py $DAYS                  # Big Picture and Close-up
echo "all done"
