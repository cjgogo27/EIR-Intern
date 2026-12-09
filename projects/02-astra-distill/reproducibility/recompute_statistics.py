"""Recheck manuscript planning arithmetic, not experimental provenance.

Run: python reproducibility/recompute_statistics.py
Requires numpy and scipy. Inputs intentionally label constructed contingencies.
No simulation, model inference, or physical robot is run by this script.
"""
from pathlib import Path
import hashlib
import json
import math
import numpy as np
from scipy.stats import beta, binomtest

HERE = Path(__file__).resolve().parent
INPUT = HERE / 'revision_analysis.json'
data = json.loads(INPUT.read_text(encoding='utf-8'))

def cp(k, n, alpha=.025):
    return (0. if k == 0 else float(beta.ppf(alpha / 2, k, n-k+1)),
            1. if k == n else float(beta.ppf(1-alpha / 2, k+1, n-k)))

def paired_interval(w, l, n):
    m = w+l
    q = cp(m, n)
    theta = cp(w, m) if m else (0., 1.)
    corners = [100*a*(2*b-1) for a in q for b in theta]
    return [min(corners), max(corners)]

native = np.array(data['native_counts'], dtype=int)
verified = np.array(data['verified_counts'], dtype=int)
assert native.shape == verified.shape == (15, 6)
assert np.all((0 <= verified) & (verified <= native) & (native <= 30))
assert native.sum(0).tolist() == data['native_totals'] == [33,150,204,195,227,257]
assert verified.sum(0).tolist() == data['verified_totals'] == [29,130,185,177,209,239]

physical = data['physical']
pc = np.array(physical['counts'], dtype=int)
assert pc.shape == (4,5) and np.all((pc >= 0) & (pc <= 20))
assert pc.sum(0).tolist() == physical['totals'] == [19,29,25,33,35]
assert physical['n_per_task'] == 20
assert physical['n_per_condition'] == 80
assert physical['primary_attempts'] == 400

# Verify the stored integer contingency certificates without re-running MILP.
# These are abstract counts, deliberately not assigned invented scene identifiers.
for family, n_tasks, n_per_task in [('verified',15,30), ('physical',4,20)]:
    joint = data['joint_feasibility'][family]
    names = joint['arms']
    marg = np.zeros((n_tasks,len(names)),dtype=int)
    task_n = np.zeros(n_tasks,dtype=int)
    for cell in joint['cells']:
        t, count, pattern = cell['task'], cell['count'], cell['pattern']
        assert isinstance(count,int) and count >= 0 and 0 <= t < n_tasks
        assert len(pattern)==len(names) and set(pattern) <= {0,1}
        task_n[t] += count
        marg[t] += count*np.array(pattern,dtype=int)
    assert task_n.tolist() == [n_per_task]*n_tasks
    expected = verified[:,1:] if family == 'verified' else pc
    assert np.array_equal(marg[:,:5], expected)
    if family == 'verified':
        assert marg.sum(0).tolist() == [130,185,177,209,239,227,217,221,214,202]
    for row in [x for x in data['statistics'] if x['family']==family]:
        first, second = row['contrast'].split(' vs ')
        second = 'Tools' if second == 'No RFT' else second
        a, b = names.index(first), names.index(second)
        w = sum(c['count'] for c in joint['cells'] if c['pattern'][a] and not c['pattern'][b])
        l = sum(c['count'] for c in joint['cells'] if c['pattern'][b] and not c['pattern'][a])
        assert (w,l)==(row['wins'],row['losses'])
        assert row['n']==n_tasks*n_per_task

for row in data['statistics']:
    w,l,n = row['wins'],row['losses'],row['n']
    assert w+l <= n
    exact_p = binomtest(w,w+l,.5).pvalue if w+l else 1.
    assert math.isclose(exact_p,row['p_exact'],abs_tol=1e-13)
    assert math.isclose(100*(w-l)/n,row['delta_pp'],abs_tol=1e-12)
    assert np.allclose(paired_interval(w,l,n),row['ci95_pp'],atol=1e-10)

for family, expected_m in [('verified',10), ('physical',3)]:
    rows = sorted([r for r in data['statistics'] if r['family']==family],key=lambda r:r['p_exact'])
    assert len(rows)==expected_m
    adjusted = 0.
    for i,row in enumerate(rows):
        adjusted = min(1.,max(adjusted,(len(rows)-i)*row['p_exact']))
        assert math.isclose(adjusted,row['p_holm'],abs_tol=1e-12)

result = {
    'arithmetic_checks_passed': True,
    'status': 'Constructed comparison scenarios; verification is arithmetic only, not measurement validation.',
    'input_sha256': hashlib.sha256(INPUT.read_bytes()).hexdigest(),
    'native_totals': native.sum(0).tolist(),
    'verified_totals': verified.sum(0).tolist(),
    'verified_source_tasks_n210': verified[8:].sum(0).tolist(),
    'verified_additional_tasks_n240': verified[:8].sum(0).tolist(),
    'physical_totals_n80': pc.sum(0).tolist(),
    'primary_attempts':400,
    'joint_contingency_families_checked':2,
    'paired_tests_checked':len(data['statistics']),
    'data_provenance_warning':'Paired counts cannot be inferred from success margins. Synthetic joint cells are not episode logs.'
}
(HERE/'arithmetic_check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2))
