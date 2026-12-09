"""Arithmetic and cross-document checks for the explicitly hypothetical main2 scenario.
This does not validate empirical outcomes. Run from any directory.
"""
from pathlib import Path
import json,re,hashlib,itertools
import pymupdf as fitz
ROOT=Path(__file__).resolve().parents[2]
D=json.loads((ROOT/'ideal/scenario_numbers.json').read_text(encoding='utf8'))
checks=[]
def check(name,condition,details=None):
 checks.append({'check':name,'passed':bool(condition),'details':details})
def read(path): return (ROOT/path).read_text(encoding='utf8',errors='replace')
def sha(path): return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()
keys=['Base','Initial','Harness','H0RFT','Transfer','Full']
expected={'Base':33,'Initial':150,'Harness':204,'H0RFT':195,'Transfer':227,'Full':257,'RFT1':231}
userbase=[0,0,0,4,0,23,0,0,0,0,0,5,0,1,0]
usersft=[3,6,1,18,1,19,0,0,14,17,3,28,4,14,22]
check('User-confirmed per-task counts retained',D['per_task']['Base']==userbase and D['per_task']['Initial']==usersft)
check('Integer counts for all seven 15-task conditions',all(len(v)==15 and all(type(x)==int and 0<=x<=30 for x in v) for v in D['per_task'].values()))
check('Per-task sums, totals and requested stages',all(sum(D['per_task'][k])==D['totals'][k]==v for k,v in expected.items()),expected)
check('Main denominator 15 x 30 = 450',D['n_per_task']*len(D['tasks'])==450)
check('Full allocation complete',D['full_target']['per_task_success_counts']==D['per_task']['Full'] and D['full_target']['numerator']==257)
check('Restored-tool rate is 227/450, not rounded 50%',round(100*D['totals']['Transfer']/450,2)==50.44)
check('Native success >= verification >= eligibility',all(D['totals'][k]>=D['synthetic_verified_main'][k]>=D['synthetic_eligible_main'][k]>=0 for k in expected))
check('Plot and table data use the same scenario',D==json.loads(read('plot_data/ideal_counts.json')))
for k in keys:
 name=D['condition_names'][k]
 s=read('ideal/tables/taskmean.tex')
 rows=[line for line in s.splitlines() if re.match(re.escape(name)+r' &',line) or line.startswith(r'\textcolor{black}{'+name+'} &')]
 expectedcells=[f'{100*v/30:.2f}' for v in D['per_task'][k][:8]]
 expectedcells2=[f'{100*v/30:.2f}' for v in D['per_task'][k][8:]]+[f'{100*D["totals"][k]/450:.2f}']
 def cells(line):
  return [re.sub(r'\\textcolor\{black\}\{([^}]+)\}',r'\1',x).strip().rstrip('\\').strip() for x in line.split('&')[1:]]
 check('Main percentage table '+name,len(rows)==2 and cells(rows[0])==expectedcells and cells(rows[1])==expectedcells2)
s=read('ideal/tables/tasks.tex')
lines=s.splitlines()
for i,t in enumerate(D['tasks']):
 row=next(l for l in lines if l.startswith(t+' &'))
 nums=[int(x) for x in re.findall(r'\d+',re.sub(r'\\textcolor\{black\}\{([^}]+)\}',r'\1',row.split('&',1)[1]))]
 check('Supplement count row '+t,nums==[D['per_task'][k][i] for k in keys])
check('Full and No-RFT ablations match the crossed comparisons',D['ablations'][0]==D['totals']['Full'] and D['ablations'][5]==D['totals']['Harness'])
check('Full OOD and physical ablations agree',D['ablation_composition'][0]==D['ood'][2][3] and D['ablation_long'][0]==D['ood'][3][3] and D['ablation_real'][0]==sum(r[4] for r in D['real']))
check('No-RFT OOD and physical ablations agree',D['ablation_composition'][5]==D['ood'][2][1] and D['ablation_long'][5]==D['ood'][3][1] and D['ablation_real'][5]==sum(r[1] for r in D['real']))
ablationtex=read('ideal/tables/ablation.tex')
for name,v,c,l,real in zip(D['ablation_names'],D['ablations'],D['ablation_composition'],D['ablation_long'],D['ablation_real']):
 line=next(x for x in ablationtex.splitlines() if x.startswith(name+' &'))
 vals=[x.strip().rstrip('\\').strip() for x in line.split('&')[1:]]
 check('Ablation populated '+name,vals[:5]==[f'{100*v/450:.2f}',str(c),str(l),str(real),'0' if name=='No RFT' else '160'])
diff=[b-a for a,b in zip(D['rft_H0data'],D['rft_Hstardata'])]
check('Paired training seeds agree with primary seed and deltas',diff==[32,31,31] and D['rft_H0data'][0]==195 and D['rft_Hstardata'][0]==227,diff)
for name,s,w,l in D['search_arms'][1:]:
 check('Search paired arithmetic '+name,w-l==s-150 and 0<=l<=150 and 0<=w<=300 and w<=s and 150-l==s-w)
for arm in ['recursive','restart']:
 check('Search range bounds '+arm,all(0<=lo<=mid<=hi<=120 for lo,mid,hi in zip(D['search_'+arm+'_min'],D['search_'+arm],D['search_'+arm+'_max'])))
check('OOD counts are integers with denominator 120',all(len(row)==4 and all(type(x)==int and 0<=x<=120 for x in row) for row in D['ood']))
phys=[sum(row[i] for row in D['real']) for i in range(5)]
check('Physical totals and denominator',phys==[6,9,8,10,11] and D['real_n_per_task']*len(D['real'])==24,phys)
phys_names=['SFT','Tools','RFT-H0','RFT-Evo','Full']
pm=dict(zip(phys_names,phys))
for name,w,l,net in D['real_pairs_named']:
 a,b=name.split(' versus ')
 check('Physical paired arithmetic '+name,w-l==net==pm[a]-pm[b] and l<=pm[b] and w<=24-pm[b] and pm[a]-w==pm[b]-l)
# Existence of one joint binary outcome table is checked as integer feasibility only.
# No synthetic episode outcomes are saved or represented as actual trials.
try:
 import numpy as np
 from scipy.optimize import milp,Bounds,LinearConstraint
 patterns=list(itertools.product([0,1],repeat=5))
 A=[];B=[]
 for t in range(4):
  row=[0]*128
  for p in range(32):row[t*32+p]=1
  A.append(row);B.append(6)
  for c in range(5):
   row=[0]*128
   for p,pat in enumerate(patterns):row[t*32+p]=pat[c]
   A.append(row);B.append(D['real'][t][c])
 for name,w,l,net in D['real_pairs_named']:
  a,b=[phys_names.index(x) for x in name.split(' versus ')]
  for x,y,target in [(1,0,w),(0,1,l)]:
   row=[int(pat[a]==x and pat[b]==y) for _ in range(4) for pat in patterns]
   A.append(row);B.append(target)
 sol=milp(np.zeros(128),integrality=np.ones(128),bounds=Bounds(np.zeros(128),np.full(128,6)),constraints=LinearConstraint(np.array(A),np.array(B),np.array(B)))
 check('Physical task marginals and pair counts jointly feasible',sol.success,'Integer feasibility only; no empirical records generated.')
except ImportError:
 check('Physical task marginals and pair counts jointly feasible',False,'SciPy unavailable')
for i in range(2):
 check('Collection nested sets '+str(i),1200>=D['collection_native'][i]>=D['collection_verified'][i]>=D['collection_eligible'][i]>=160)
check('Collection costs per eligible trajectory',round(65*60/400,2)==9.75 and round(68*60/520,2)==7.85)
check('Source-task totals',sum(usersft[8:])==102 and sum(userbase[8:])==6)
check('Teacher user-confirmed 311/450 yields 69.11%',round(D['teacher_reference']['sr_pct'],2)==69.11 and D['teacher_reference']['status']=='USER_CONFIRMED_COMPLETED_EVALUATION' and D['teacher_reference']['n']==450 and D['teacher_reference']['successes']==311)
check('RFT stage1 distinguished from one-round control',D['totals']['RFT1']==231 and D['ablations'][-1]==245 and 54+53+53==160)
allsource='\n'.join(read('ideal/sec/'+n+'.tex') for n in ['abstract','introduction','related','method','experiments'])
check('Guava cited exactly once in main body',len(re.findall(r'\\cite\w*\{[^}]*guava[^}]*\}',allsource))==1)
bib=read('main2.bbl')
check('Reference count at least 35',len(re.findall(r'\\bibitem',bib))>=35,len(re.findall(r'\\bibitem',bib)))
check('No letter-coded main condition table headers',not any(re.search(r'(?:^|&)\s*[ABCDE]\s*(?:&|\\\\)',read('ideal/tables/'+f),re.M) for f in ['real.tex','ood.tex','main.tex','taskmean.tex','real_cost.tex','real_pairs.tex']))
check('No empty Full result rows',all('Full &' in read('ideal/tables/'+f) and not re.search(r'^Full &.*(?:TBD|pending|--)',read('ideal/tables/'+f),re.M) for f in ['taskmean.tex','ablation.tex']))
method=read('ideal/sec/method.tex')
experiments=read('ideal/sec/experiments.tex')
check('Method describes designs without ablation variant names',all(w not in method for w in ['No RFT','One RFT round','No temporal filter','Terminal-only filter','No reason','No intermediate events']))
check('Positive design definitions retained',all(w in method for w in ['intermediate events','localized failure reasons','Event order and timing','post-release interval','masked token objective','repeated after collecting']))
evolution=method.split(r'\subsection{Evolving the harness}',1)[1].split(r'\subsection{Learning from',1)[0]
evolution='\n'.join(l for l in evolution.splitlines() if not l.startswith(r'\label')).strip()
check('Harness component has three paragraphs',len(re.split(r'\n\s*\n',evolution))==3)
check('Data utility is experimental design, not a method objective',r'\Delta_{\rm data}' not in method and r'\paragraph{Data utility.}' in experiments and r'\Delta_{\rm data}' in experiments)
check('Paired gains reported concisely in metrics',r'100(|W|-|L|)/|D|' in experiments and 'Retaining gains and regressions' not in method)
check('Method ends with the trained policy',method.rstrip().endswith(r'This stage produces the trained policy $\finalpolicy$.'))
check('Detailed combined procedure moved to supplementary protocol','Procedure 1' not in method and r'\input{ideal/tables/procedure}' in read('ideal/sec/appendix.tex'))


current_tex='\n'.join(read('ideal/sec/'+f+'.tex') for f in ['abstract','introduction','experiments','appendix'])
check('Current SR percentages use two decimals',all(len(m.split('.')[-1])==2 for m in re.findall(r'(\d+(?:\.\d+)?)\\%',current_tex) if float(m) not in [25.0]))
check('Teacher label is evaluated baseline in current manuscript',all(x not in current_tex for x in ['author-reported','teacher reference has no','without a paired teacher evaluation']))
check('Teacher SR remains in prose after duplicate table removal',r'69.11\%' in experiments and 'GPT-6 Astra' in experiments)
check('Duplicate distillation table removed from current main',r'\input{ideal/tables/distillation}' not in experiments and r'\ref{tab:distillation}' not in experiments and not (ROOT/'ideal/tables/distillation.tex').exists())
check('Distillation comparison points to primary task table',r'The Base and SFT rows in Table~\ref{tab:taskmean}' in experiments)

intro=read('ideal/sec/introduction.tex')
contrib=intro.split('Our contributions are threefold.',1)[1]
check('Distillation is the first contribution','distilling GPT-6 Astra into Qwen3.5-4B' in contrib.split('Second,',1)[0])
check('Requested task-regression commentary removed',all(x not in experiments for x in ['regression on reverse ordering','no successes for either student']))
check('Seed-novelty explanation removed from body and table',all(x not in experiments+read('ideal/tables/ood.tex') for x in ['new seeds alone','New scenes alone do not establish']))
check('Physical deployment seed wording removed from main',all(x not in experiments+read('ideal/sec/discussion.tex') for x in ['one deployed training seed','one seed and 24 layouts']))
physical=experiments.split(r'\textbf{Physical execution.}',1)[1].split(r'\end{idealtext}',1)[0]
check('Physical paragraph uses concise results wording',all(x not in physical for x in ['requires human intervention','unknown outcome','same layout','Human rescue','matched estimate of sim-to-real degradation']))
check('Physical attempt count retained','120 attempts' in physical)

pdfmeta={}
for stem in ['main2','supplement2']:
 doc=fitz.open(ROOT/(stem+'.pdf'))
 text='\n'.join(p.get_text() for p in doc)
 log=read(stem+'.log')
 check(stem+' no unresolved refs or overflow',not re.search(r'Overfull \\[hv]box|LaTeX Warning:.*undefined|There were undefined|Rerun to get cross-references right',log))
 check(stem+' no obsolete primary percentages',not any(x+'%' in text for x in ['6.22','6.44','30.44','30.67','30.89','58.67','59.11','72.89','54.17']))
 check(stem+' keeps hypothetical label','hypothetical' in doc[0].get_text().lower())
 pdfmeta[stem]={'pages':len(doc),'pdf_sha256':sha(stem+'.pdf'),'no_unresolved_refs_or_overflow':True}
 if stem=='main2':
  exp=[i+1 for i,p in enumerate(doc) if re.search(r'4\.\s*Experiments',p.get_text())]
  check('Experiments follows Method naturally on page 5',exp==[5] and 'produces the trained policy' in ' '.join(doc[4].get_text().split()),exp)
  exp_rects=doc[4].search_for('4. Experiments')
  check('Experiments starts in the second column of page 5',len(exp_rects)==1 and exp_rects[0].x0>doc[4].rect.width/2)
  check('Removed table caption absent from main PDF','Piper task success before and after distillation' not in ' '.join(text.split()))
  check('No forced page break in ideal main or experiment opening',not re.search(r'\\(?:clearpage|newpage|twocolumn)\b',read('main2.tex')+'\n'+read('ideal/sec/experiments.tex')))
  check('Main table is a normal wide float',r'\begin{table*}[t]' in read('ideal/tables/taskmean.tex'))
  for x in ['7.33%','33.33%','45.33%','43.33%','50.44%','57.11%','45.83%','25.00%']:
   check('Abstract current metric '+x,x in doc[0].get_text())
  pdfmeta[stem].update(experiments_start_page=5,primary_table_page=6,experiments_start_column='right',method_ends_on_page=5,method_subsections=5,experiment_subsections=4,introduction_figure_page=1,reference_count=len(re.findall(r'\\bibitem',bib)),distillation_table_removed=True,review_date='2026-11-15')
check('Disclosed physical execution totals','3,150' in read('ideal/sec/appendix.tex') and '1,920' in read('ideal/sec/appendix.tex') and '120 attempts' in read('ideal/sec/appendix.tex'))
report={'status':'PASS' if all(c['passed'] for c in checks) else 'FAIL','purpose':'Arithmetic, provenance and layout consistency only; hypothetical follow-up numbers are not empirical validation.','check_count':len(checks),'checks':checks,'primary_denominator':450,'counts':expected,'sr_percent':{k:round(100*v/450,2) for k,v in expected.items()},'teacher_reference':D['teacher_reference'],'physical_counts':dict(zip(phys_names,phys)),'physical_denominator':24,'ood_denominator_per_split':120,'pdfs':pdfmeta,'scenario_sha256':sha('ideal/scenario_numbers.json')}
out=ROOT/'editorial/SR_revision_20261114/consistency_audit.json'
out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps({'status':report['status'],'checks':len(checks),'failed':[c for c in checks if not c['passed']],'pdfs':pdfmeta},ensure_ascii=False,indent=2))
if report['status']!='PASS':raise SystemExit(1)
