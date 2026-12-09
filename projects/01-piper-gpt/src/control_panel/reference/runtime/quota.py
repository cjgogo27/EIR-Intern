"""One successful-complete replacement candidate per frozen rejected-source ticket.
Candidates are held for the independent review; they are never approvals here.
"""
from collections import Counter

def occupancy(spec, inventory, entries):
    counts={t:{k:{'collected':0,'pending':0,'active':0,'target':spec[k+'_targets'][t]} for k in ('base','branch')} for t in spec['tasks']}
    tickets={r['raw_sha256']:r for r in inventory['replacement_tickets']}
    done=set();active=set()
    for e in entries:
        rid=e.get('replacement_of')
        if rid not in tickets:continue
        if (e.get('result') or {}).get('collection_quota_passed'):done.add(rid)
        elif e.get('result') is None:active.add(rid)
    for rid in done|active:
        r=tickets[rid];counts[r['task']][r['kind']]['collected' if rid in done else 'active']+=1
    for v in counts.values():
        for c in v.values():
            c['remaining_collected']=max(0,c['target']-c['collected'])
            c['dispatch_capacity']=max(0,c['target']-c['collected']-c['active'])
    return counts

def choose(spec, inventory, entries):
    occupied={e.get('replacement_of') for e in entries if e.get('result') is None or (e.get('result') or {}).get('collection_quota_passed')}
    attempts=Counter(e.get('replacement_of') for e in entries)
    available=[r for r in inventory['replacement_tickets'] if r['raw_sha256'] not in occupied]
    if not available:return None
    r=min(available,key=lambda r:(attempts[r['raw_sha256']],spec['tasks'].index(r['task']),r['raw_sha256']))
    assert r['kind']=='base','Branch replacements require audited parent selection in a later frozen wave'
    return {'task':r['task'],'kind':r['kind'],'replacement_of':r['raw_sha256'],'replacement_source':r['source']}
