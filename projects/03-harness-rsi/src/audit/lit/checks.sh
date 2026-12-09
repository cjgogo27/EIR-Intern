#!/bin/bash
cd /data2/cjtest_beat/rsi
PY=/data2/cjtest_beat/envs/libero_v/bin/python
echo "--- grep propos"
grep -ril propos code scripts 2>/dev/null | head -20
echo "--- grep meta"
grep -ril meta code scripts 2>/dev/null | head -20
echo "--- power_table keys"
$PY - <<'PY'
import json
d = json.load(open('res/power_table.json'))
print(list(d['mde80_pp'].keys()))
l = json.load(open('res/loop.json'))
print('naive champion:', l['naive']['final_champion'])
print('guardrail champion:', l['guardrail']['final_champion'])
s = json.load(open('res/stats_H12_prompt2.json'))
print('H12 n_keys', s['grid']['n_keys'], 'p_d_first', s['p_d_first'], 'mde', s['mde80_pp'])
s = json.load(open('res/stats_H01_exec2.json'))
print('H01 n_keys', s['grid']['n_keys'], 'p_d_first', s['p_d_first'], 'mde', s['mde80_pp'])
PY
echo "--- files in rounds/"
ls -la rounds | head