#!/bin/bash
# lit_fetch.sh OUTDIR ID [ID...]
set -u
OUT="$1"; shift
mkdir -p "$OUT/html" "$OUT/txt"
PY=/data2/cjtest_beat/envs/libero_v/bin/python
[ -x "$PY" ] || PY=python3
for id in "$@"; do
  abs=$(curl -sL -m 40 "https://arxiv.org/abs/$id")
  title=$(printf '%s' "$abs" | sed -n 's/.*<title>\(.*\)<\/title>.*/\1/p' | head -1)
  printf '%s\t%s\n' "$id" "$title" >> "$OUT/titles.tsv"
  f="$OUT/html/$id.html"
  code=$(curl -sL -m 90 -o "$f" -w '%{http_code}' "https://arxiv.org/html/$id")
  if [ "$code" != "200" ] || [ ! -s "$f" ]; then
    code=$(curl -sL -m 90 -o "$f" -w '%{http_code}' "https://ar5iv.labs.arxiv.org/html/$id")
  fi
  size=$(wc -c < "$f")
  printf '%s\thttp=%s\tsize=%s\n' "$id" "$code" "$size" >> "$OUT/fetch.log"
  if [ "$size" -gt 2000 ]; then
    "$PY" "$OUT/strip.py" "$f" "$OUT/txt/$id.txt" 2>/dev/null || true
  fi
done
cat "$OUT/fetch.log"