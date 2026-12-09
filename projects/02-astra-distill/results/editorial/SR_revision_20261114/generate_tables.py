from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[2]
D=json.loads((ROOT/'ideal/scenario_numbers.json').read_text(encoding='utf8'))
T=ROOT/'ideal/tables'
def put(name,s): (T/name).write_text(s+'\n',encoding='utf8')
def sr(n,d=450): return f'{100*n/d:.2f}'
def black(v): return r'\textcolor{black}{'+str(v)+'}'
def rows(items): return '\n'.join(' & '.join(map(str,r))+r' \\' for r in items)
def table(name,caption,label,header,items,spec=None,wide=False,red=True):
 spec=spec or ('l'+'r'*(len(header)-1))
 kind='table*' if wide else 'table'
 put(name,r'\begin{'+kind+r'}[t]'+'\n'+r'\centering'+('\n'+r'\color{idealred}' if red else '')+'\n'+r'\caption{'+(r'\textcolor{idealred}{'+caption+'}' if red else caption)+'}\n'+r'\label{'+label+'}\n'+r'\footnotesize\setlength{\tabcolsep}{3.5pt}'+'\n'+r'\begin{tabular}{@{}'+spec+r'@{}}\toprule'+'\n'+rows([header])+'\n'+r'\midrule'+'\n'+rows(items)+'\n'+r'\bottomrule\end{tabular}'+'\n'+r'\end{'+kind+'}')
names=['Base','SFT','Tools','RFT-H0','RFT-Evo','Full']
keys=['Base','Initial','Harness','H0RFT','Transfer','Full']
items=[]
for name,k in zip(names,keys):
 vals=[name]+[sr(v,30) for v in D['per_task'][k][:8]]
 items.append([black(v) for v in vals] if k in ['Base','Initial'] else vals)
first=rows(items)
items=[]
for name,k in zip(names,keys):
 vals=[name]+[sr(v,30) for v in D['per_task'][k][8:]]+[sr(D['totals'][k])]
 items.append([black(v) for v in vals] if k in ['Base','Initial'] else vals)
second=rows(items)
put('taskmean.tex',r"""\begin{table*}[t]\centering\small\color{idealred}
\caption{\textcolor{idealred}{Task success rate (\%) on 15 simulated tasks, 30 scenes per task. Black Base/SFT rows reproduce the supplied evaluation counts; red rows are the ideal comparisons. Tools only keeps the SFT student fixed. Both data-source RFT rows use $H_0$ at test time; Full Term uses the evolved-data student with $H_\star$. Mean weights all tasks equally.}}
\label{tab:taskmean}\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lrrrrrrrr@{}}\toprule
Condition & Carrot & Tomato & Lemon & Pot & Rev. stack & Rev. order & Bin/tray & Set table \\
\midrule
"""+first+r"""
\midrule
Condition & Can & Order & Tray cube & Basket & Drawer & Shell & Red items & Mean (\%) \\
\midrule
"""+second+r"""
\bottomrule\end{tabular}\end{table*}""")
source=list(range(8,15))
items=[[t,sr(a,30),sr(b,30)] for t,a,b in zip(D['tasks'],D['per_task']['Base'],D['per_task']['Initial'])]
items += [['Seven source tasks','2.86',sr(sum(D['per_task']['Initial'][i] for i in source),210)],['All 15 tasks','7.33','33.33']]
table('external_tasks.tex',r'Piper task success before and after distillation, using the supplied per-task counts. Each model has 30 attempts per task. All-task totals are 33/450 and 150/450.','tab:distillationfull',['Task',r'Qwen base (\%)',r'SFT (\%)'],items,red=False)
items=[]
for i,t in enumerate(D['tasks']):
 vals=[t]+[D['per_task'][k][i] for k in keys]
 vals[1]=black(vals[1]);vals[2]=black(vals[2])
 items.append(vals)
items += [['Total /450',black(33),black(150),204,195,227,257],[r'SR (\%)',black('7.33'),black('33.33'),'45.33','43.33','50.44','57.11']]
table('tasks.tex',r'Per-task native successes out of 30. Black Base/SFT counts reproduce the supplied table; subsequent stages are the ideal comparison. The Full total 257/450 corresponds to a 57.11\% task success rate.','tab:tasks',['Task','Base','SFT','Tools','RFT-H0','RFT-Evo','Full'],items,wide=True)
stagekeys=['Base','Initial','Harness','RFT1','H0RFT','Transfer','Full']
actual_total=[black(D['totals'][k]) if k in ['Base','Initial'] else D['totals'][k] for k in stagekeys]
rates=[black(sr(D['totals'][k])) if k in ['Base','Initial'] else sr(D['totals'][k]) for k in stagekeys]
items=[['Task successes /450']+actual_total,[r'Task SR (\%)']+rates,
 ['Full-verifier passes /450']+[D['synthetic_verified_main'][k] for k in stagekeys],
 ['Eligible episodes /450']+[D['synthetic_eligible_main'][k] for k in stagekeys],
 ['Unknown outcomes /450',14,12,6,5,7,5,4],
 ['Process violations /450',37,31,15,12,20,16,10],
 ['Mean actions /episode',19.4,17.3,15.8,14.9,16.0,15.5,14.1],
 ['Mean episode time (s)',176,160,149,142,153,146,134],
 ['Decision latency (ms)',790,810,812,818,820,820,820],
 ['Initial SFT records',0,1041,1041,1041,1041,1041,1041],
 ['Unique RFT records',0,0,0,54,160,160,160],
 ['Parameters (B)']+[4.54]*7]
table('main.tex',r'Seven stage configurations on the same 450 simulation scenes. Task SR is the primary metric; full-verifier acceptance and eligibility are separate. Black Base/SFT task counts come from the supplied table. Other entries are the ideal scenario. Stage 1 uses the first 54 records; One RFT round in the ablation uses all 160. RFT-H0 and RFT-Evo restore $H_0$.','tab:main',['Metric','Base','SFT','Tools','RFT-stage1','RFT-H0','RFT-Evo','Full'],items,wide=True)
items=[[n,sr(v),c,l,r,0 if n=='No RFT' else 160,lat] for n,v,c,l,r,lat in zip(D['ablation_names'],D['ablations'],D['ablation_composition'],D['ablation_long'],D['ablation_real'],[820,819,821,818,820,812,819])]
table('ablation.tex',r'Design ablations under a common task-success evaluator. Reason/event variants remove the localized evidence in Sections~\ref{sec:problem} and~\ref{sec:evolution}; filter variants weaken training acceptance from Section~\ref{sec:evolution}. No RFT removes the update in Section~\ref{sec:rft}; One RFT round changes its schedule. All data-trained variants use 160 task-matched records and equal token updates; Supplementary Section A specifies each intervention.','tab:ablation',['Variant',r'Sim SR (\%)','Comp. /120','Long /120','Real /24','RFT records','Latency ms'],items,wide=True)
items=[]
for n,su,w,l in D['search_arms']:
 n={'H0 (no search)':'SFT (no search)','Restart from H0':r'Restart from $H_0$'}.get(n,n)
 items.append([n,su,0 if w is None else w,0 if l is None else l])
table('search.tex',r'Fixed-student task-success comparison with 24 proposal slots and a 288-episode development budget. Wins/losses use the native endpoint on the same 450 scenes. Full verification remains the search acceptance and training-quality check.','tab:search',['Search strategy','Success /450','Wins','Losses'],items)
items=[[r,f"{a} ({b}--{c})",f"{d} ({e}--{f})"] for r,a,b,c,d,e,f in zip(D['search_rounds'],D['search_recursive'],D['search_recursive_min'],D['search_recursive_max'],D['search_restart'],D['search_restart_min'],D['search_restart_max'])]
table('rounds.tex',r'Frozen search snapshots evaluated after search on a separate 120-scene suite. Task successes are medians over three constructed search-run outcomes; parentheses give min--max, not confidence intervals.','tab:rounds',['Round','Recursive successes','Restart successes'],items)
table('training_seeds.tex',r'Equal-data RFT evaluated with $H_0$ on the same 450 scenes. Each row is a paired training seed; scenes are not independent additional instances across seeds.','tab:training_seeds',['Training seed','RFT-H0','RFT-Evo','Difference'],[[str(i+1)+(' (main)' if i==0 else ''),a,b,f'+{b-a}'] for i,(a,b) in enumerate(zip(D['rft_H0data'],D['rft_Hstardata']))])
table('data_yield.tex',r'Independent equal-budget collection with the initial SFT student: 1,200 attempts per source. Task success, full verification, and training eligibility use successively stricter criteria.','tab:data_yield',['Metric','SFT','Tools'],[
['Task successes',560,680],['Full-verifier passes',450,590],['Eligible trajectories',400,520],[r'Eligible yield (\%)','33.33','43.33'],['Unique records for equal-data RFT',160,160],['Tasks represented',7,7],['Process violations /1,200',126,48],['Unknown /1,200',42,18],['Collection GPU-hours',65,68],['GPU-min /eligible trajectory','9.75','7.85']])
# Keep the compact in-flow form used by the main manuscript for OOD and hardware.
def flowtable(name,caption,label,header,items,spec=None):
 table(name,caption,label,header,items,spec=spec)
 f=T/name;s=f.read_text(encoding='utf8').replace(r'\begin{table}[t]',r'\par\medskip\noindent\begin{minipage}{\columnwidth}').replace(r'\caption{',r'\captionof{table}{').replace(r'\end{table}',r'\end{minipage}\par\medskip')
 s=s.replace(r'\tabcolsep}{3.5pt}',r'\tabcolsep}{2.5pt}')
 f.write_text(s,encoding='utf8')
flowtable('ood.tex',r'Four disjoint shifts with 120 scenes each. Entries are native task successes.','tab:ood',['Split','SFT','Tools','RFT-Evo','Full'],[[n]+v for n,v in zip(['Unseen layout','Unseen object','Novel composition','Long horizon'],D['ood'])])
phys=[sum(r[i] for r in D['real']) for i in range(5)]
flowtable('real.tex',r'Physical Piper: six reset-matched layouts per task, five conditions (120 attempts). SFT, Tools, RFT-H0, RFT-Evo, and Full have the same definitions as in the simulation tables.','tab:real',['Task','SFT','Tools',r'\shortstack{RFT\\H0}',r'\shortstack{RFT\\Evo}','Full'],[[n]+v for n,v in zip(['Can in bin','Shell game','Apple/juice order','Reverse cube stack'],D['real'])]+[['Total /24']+phys,[r'SR (\%)']+[sr(n,24) for n in phys]])
table('real_pairs.tex',r'Physical paired changes over 24 shared layouts. Constructed wins minus losses agree with the marginal success differences; these are not new recorded trials.','tab:real_pairs',['Contrast','Wins','Losses','Net'],D['real_pairs_named'])
table('source.tex',r'Source-task mechanism replication on 30 matched development scenes. These small pilots diagnose changes rather than estimate final held-out performance.','tab:source',['Task /cost','SFT','Tools'],[['Can in bin /10',4,6],['Remove cube /10',1,4],['Red objects /10',7,8],['Total /30',12,18],['Paired gains /losses','0 /0','7 /1'],['Mean actions',13.7,12.1],['Mean calls',14.4,12.8],['Mean time (s)',344,316],['Median contact peak (mm)',.99,.82],['Maximum contact peak (mm)',8.19,7.64]])
table('complex.tex',r'Complex-task pilot: four matched development scenes per task. Replay is needed for mechanism attribution.','tab:complex',['Task','SFT','Tools','Wins','Losses'],[['Ordering /4',1,2,1,0],['Shell game /4',1,2,1,0]])
table('mechanism.tex',r'Mechanism pilot: four matched scenes per task. H2 corrects release, H3 adds orientation screening, H4 adds recovery. Trigger counts are events.','tab:mechanism',['Metric',r'$H_0$',r'$H_2$',r'$H_3$',r'$H_4$'],[['Tomato near potato /4',1,1,2,2],['Reverse cube stack /4',0,1,1,2],['Release corrections',0,7,7,6],['Orientation reselections',0,0,8,7],['Recovery triggers',0,0,0,6],['Mean calls',20,19,17,15],['Mean time (s)',333,325,309,294]])
p=T/'termcost.tex';s=p.read_text(encoding='utf8').replace('16.25 & 11.66','9.75 & 7.85');p.write_text(s,encoding='utf8')
put('astra_reference_note.tex',r'GPT-6 Astra achieves an average task success rate of 69.11\% as the evaluated teacher baseline (311/450). The Qwen3.5-4B student achieves 7.33\% before distillation and 33.33\% after distillation, corresponding to 33 and 150 successes among 450 attempts.')
print('Regenerated native-SR tables; hypothetical secondary metrics remain separate.')

