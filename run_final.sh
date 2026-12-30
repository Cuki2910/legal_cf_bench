#!/bin/sh
# Planned final API runs (docs/FINAL_PLAN.md). Resumable: rerun after a failure; saved answers are never asked again.
set -e
cd "$(dirname "$0")"
R=data/real_v2
for r in 1 2; do for p in pA pB; do
  for m in 'cx/gpt-6.1-sol' 'cx/gpt-6-luna[1m]' 'cc/claude-haiku-4-5-20251001'; do
    python3 -m lcb.real run --out $R --model "$m" --prompt $p --repeat $r
    python3 -m lcb.v2 run --out data/v2_1 --model "$m" --split test --prompt $p --repeat $r
  done
done; if [ $r = 1 ]; then python3 -m lcb.challenger generate --root $R --out $R/challenger --model 'cx/gpt-6.1-sol' --split test --n 1 --labels yes no --per-label 1; fi; done
echo ALL_DONE
