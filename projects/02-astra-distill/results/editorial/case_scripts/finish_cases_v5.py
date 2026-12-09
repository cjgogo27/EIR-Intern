from pathlib import Path
import json,hashlib,shutil,csv,re,textwrap
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from PIL import Image
R=Path('E:/CVPR/cvpr2027_comparison_v5_20261108');A=R/'case_library';S=A/'source';O=A/'deliverable';P=R/'paper'
rd=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
cs=rd(O/'CASE_AUDIT.json');by={c['id']:c for c in cs};idx=rd(A/'EXPANDED_INDEX.json');idx0=rd(A/'REMOTE_INDEX.json')
F=P/'figures/cases_v5';F.mkdir(exist_ok=True);(O/'paper_figures').mkdir(exist_ok=True)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'pdf.fonttype':42,'ps.fonttype':42,'axes.spines.top':False,'axes.spines.right':False})
notes={
'C01':('找杯：固定学生下工具修复','H0失败，Full与NoReason均成功。Full日志有3次抓前等待；后续模型调用也改变，不能把全部收益归于一个等待参数。','支持工具干预能够改变执行并在局部恢复任务；不证明Full优于NoReason。'),
'C02':('罐子：消融组修复、完整组未修复','H0与Full失败，NoReason成功。Full接触峰值较高；保留完整组的失败避免选择性展示。','支持局部工具收益，削弱仅凭这些案例宣称推理模块不可或缺。'),
'C03':('逆序堆叠：消融组的成功','H0与Full失败，NoReason成功，日志记录7次stall abort和2次被拒绝的IK retry。','成功发生在NoReason，不能用作Full推理优势证据；拒绝的重试不是成功恢复。'),
'C04':('都成功时仍有动作和接触差异','H0/Full/NoReason均成功，分别16/19/11动作；接触峰值约2.20/9.89/1.45 mm。','支持成功、成本与过程代价应分开报告；不把更激进的执行自动算更好。'),
'C05':('找杯跨轮：失败→成功→失败','Full_s2第1/2/3轮分别失败/成功/失败，25/14/25动作。第2轮程序抓前等待5步，日志实际触发2次；第3轮更多改动并未更好。','支持候选修复与选择拒绝退化；第2轮全开发集被接受、第3轮被拒绝。旧轮次含跨GPU复用，不能当严密单因素因果实验。'),
'C06':('第二个找杯跨轮修复','同一谱系另一场景，第1/2/3轮失败/成功/失败，25/18/25动作。','同一候选在两个开发场景可见局部收益，但不是第二条独立搜索谱系或多seed复现。'),
'C07':('排序：端点成功不能代替保持验证','第1轮通过；第2轮失败；第3轮result记录native成功，但31个保持采样仅索引14和16成功，最终released=false，predicate=fail。','真实支撑端点标记与稳定完成之间的差异；未建立盲审混淆矩阵，也不意味着整个评价器充分。'),
'C08':('无推理分支的暂时堆叠收益','NoReason_s1第1/2/3轮失败/成功/失败，动作均20；第3轮接触峰值升至约11.54 mm。','显示非单调候选变化；不能把所有跨轮修复都归功于推理反馈。'),
'C09':('RSI早期修复罐子','H0和第1轮失败，第2与23轮成功；动作6/6/8/9。','第2轮出现局部修复；后续成功不等于新能力或持续增长。'),
'C10':('RSI较晚排序修复及完整时间线','H0、第1/2/3轮失败；全部已执行候选中首次成功在第9轮T0，第23、34轮也成功。第9轮全D8最大接触增量2.711 mm，亲本未替换；第23、34轮也未晋级。','支持经过多轮提出局部有效候选，不能支持单调/累积提升；这不是第23轮才第一次成功。'),
'C11':('RSI用一个任务成功交换另一个','shell的H0和第1轮成功，第2轮失败，第23轮成功，第64轮失败。','与C09一起解释第2轮总体成功数没有提高；必须报告退化场景。'),
'C12':('代码新颖不等于行为新颖','第2/47/64轮三条记录的动作、参数、返回和仿真时间全部相同（忽略墙钟耗时）。','这是行为去重诊断，不能当作三次独立进步；fixture等价不能推广为所有输入等价。'),
'C13':('手写多调用正对照','native与identity均失败25动作/5失败调用；手写observe_demo成功14动作/1失败调用。同一次provider提案执行两次home_pose。','证明接口可实施多调用且此控制有局部作用；不是自动进化产物。'),
'C14':('接口放开仍未恢复堆叠','H0和递归r1/r2/r3/r6均失败。失败调用4降为3，但任务未完成。','失败调用减少不是任务能力提升；各轮工程修订不同，需保留版本来源。'),
'C15':('初始监督学习的找杯收益（一）','相同H0下，Base失败25动作/13失败调用；初始SFT成功14动作/2失败调用。','支持初始SFT行为迁移的个案；不是进化工具采集数据后的RFT。'),
'C16':('初始监督学习的找杯收益（二）','相同H0下，Base失败25动作/12失败调用；SFT成功14动作/1失败调用。','第二个配对场景，不能当成独立训练seed。'),
'C17':('手写工具组件对照','H0与H2失败，H3与H4原生成功。H3有endpoint screening和bounded release；部分工具调用仍失败。','H2/H3/H4是手写变体，不是自动迭代轮；说明原生目标完成不等于动作全成功。'),
'C18':('Guava外部SFT局部增益','取托盘方块：checkpoint99失败10动作，checkpoint142成功8动作。后者日志含release，前者一直move；两者没有工具错误。','外部数据SFT的局部收益，不是自采样RFT；完整15任务总体143/450降至124/450。'),
'C19':('Guava外部SFT退化','苹果排序：checkpoint99成功25动作，checkpoint142失败7动作；新模型两次grasp失败并缺少原模型的get_position_and_size调用。','这是动作序列差异，不足以单独证明遗忘机制；与C18并列避免只选获益案例。'),
'C20':('原生评价遗漏的桌外苹果','Full_s2原生成功且31/31保持通过，但最终apple_main世界z约0.0646 m，桌体参考z=0.775 m；原始视频显示苹果落到桌外。','事后未盲审的规格缺口，不能伪造参考标签或算成已标定假阳性率。')}
en={
'C01':'Tool intervention recovers this scene; both Full and NoReason pass.',
'C02':'NoReason recovers this scene; Full does not. Preserve this counterexample.',
'C03':'Stacking recovery occurs in NoReason, not Full; rejected retries are not successful repairs.',
'C04':'All pass, but action counts and contact costs differ.',
'C05':'Round 2 repairs the scene; round 3 regresses. Whole-set selection accepts r2 and rejects r3.',
'C06':'A second development scene improves at r2; this is the same search lineage, not replication.',
'C07':'Native result says success at r3; only 2/31 hold samples pass and the final release check fails.',
'C08':'The NoReason lineage also has a transient r2 recovery; success is not monotonic.',
'C09':'Early local recovery at r2; later success does not imply new behavior.',
'C10':'First local success is r9/T0. Later local successes are not parent promotions.',
'C11':'The r2 candidate loses a previously successful shell scene while gaining a can scene.',
'C12':'Three source variants produce identical recorded actions and simulation times, excluding walltime.',
'C13':'Handwritten multi-call positive control; capability evidence, not automatic evolution.',
'C14':'Expanded-interface search does not solve this stacking scene.',
'C15':'Initial supervised policy improves this pair under H0; not post-evolution RFT.',
'C16':'Second initial-SFT pair, not a second independent training run.',
'C17':'Handwritten H0/H2/H3/H4 variants; these are not search generations.',
'C18':'External-data SFT improves tray removal locally; overall 15-task SR decreases.',
'C19':'External-data SFT regresses on sorting; retain losses beside gains.',
'C20':'Native and hold checks pass despite an off-table apple. Post-hoc, unblinded specification gap.'}

# Preserve stage-specific program bindings rather than identifying a logical alias by its display name.
for c in cs:
 dest=O/c['id'];rows=[]
 for v in c['variants']:
  p=S/v['source'].removeprefix('/data2/r1/');out=dest/v['label'];arm=v['source'].split('/episodes/')[1].split('/')[0];bound=[]
  for par in list(p.parents)[:5]:
   if not (par/'job.json').exists():continue
   j=rd(par/'job.json')
   for x in j.get('arms',[]):
    if x.get('name')==arm and x.get('program_path'):
     sp=S/x['program_path'].removeprefix('/data2/r1/')
     if sp.exists():shutil.copy2(sp,out/'proposed_program.py');bound.append({'path':x['program_path'],'sha256':sha(sp)})
   break
  v['proposed_program_bindings']=bound
  ac=rd(p/'actions.json');ev=rd(p/'candidate_events.json') if (p/'candidate_events.json').exists() else []
  for n,x in enumerate(ac):rows.append({'variant':v['label'],'action_index':n+1,**{k:x.get(k) for k in ['provider_call','tool','arguments','ok','start_sim_time','end_sim_time','result']}})
  # Never imply an unverified one-to-one alignment between saved observation PNGs and calls.
  v['image_alignment']='Representative native observation indices; exact pre/post-command timing has not been independently established. Endpoint is last recorded model observation, not a rendered post-hold state.'
  for f in v['frames']:f['alignment']=v['image_alignment']
 with (dest/'ACTIONS.tsv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter='\t');w.writeheader();w.writerows([{k:json.dumps(val,ensure_ascii=False) if isinstance(val,(list,dict)) else val for k,val in row.items()} for row in rows])
 c['editorial_analysis']=dict(zip(['title','finding','claim_boundary'],notes[c['id']]))
 (dest/'case_audit.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
 lines=[f"# {c['id']} {notes[c['id']][0]}",f"任务 `{c['task']}`；seed `{c['seed']}`。",notes[c['id']][1],notes[c['id']][2], '\n|版本|原生成功|过程谓词|动作|失败调用|保持通过|接触峰值mm|','|---|---|---|---:|---:|---|---:|']
 for v in c['variants']:lines.append(f"|{v['label']}|{v['native_success']}|{v['predicate_verdict']}|{v['action_count']}|{v['failed_calls']}|{v['hold_native_passes']}/{v['hold_frames']}|{v['contact_mm']}|")
 lines+=['\n五份初始文件逐文件SHA一致。跨GPU/版本条件保留在各variant/evidence/job和gpu记录；文件一致不代表所有执行因素相同。','图片是原始模型观测；文件名pre_critical/post_critical仅为选择槽位，**不保证精确位于单个调用前后**，准确索引与源文件见FRAME_MANIFEST。动作时序以ACTIONS.tsv和actions.json为准。','没有新增仿真、训练、人工盲审或真机。native success、predicate pass和training eligibility不是同一标签。','\n## 来源']
 for v in c['variants']:lines.append(f"- {v['label']}: `{v['source']}`；程序：{json.dumps(v['proposed_program_bindings'],ensure_ascii=False)}")
 (dest/'README.zh.md').write_text('\n\n'.join(lines),encoding='utf-8')
(O/'CASE_AUDIT.json').write_text(json.dumps(cs,ensure_ascii=False,indent=2),encoding='utf-8')
(O/'FRAME_MANIFEST.json').write_text(json.dumps([f for c in cs for v in c['variants'] for f in v['frames']],ensure_ascii=False,indent=2),encoding='utf-8')
meta={k:v for k,v in {**idx0['metadata'],**idx['metadata']}.items() if any(x in k for x in ['Full_s2','NoReason_s1','E_final_registration','r00002/','r00009/','r00023/','r00034/','r00047/','r00064/'])}
(O/'SELECTION_METADATA.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
for n in ['DOWNLOAD_MANIFEST.json','ENRICH_MANIFEST.json','MEDIA_INVENTORY.json']:shutil.copy2(S/n,O/n)

def variant(cid,label):return next(v for v in by[cid]['variants'] if v['label']==label)
def panel(ax,cid,label,frame='endpoint',title=None):
 v=variant(cid,label);ax.imshow(Image.open(O/cid/label/(frame+'.png')));ax.axis('off')
 status='PASS' if v['native_success'] else 'FAIL';ax.set_title(title or f"{label}: {status}\n{v['action_count']} calls; {v['failed_calls']} failed",fontsize=8,pad=3)
def save(fig,name):
 fig.savefig(F/(name+'.pdf'),bbox_inches='tight',pad_inches=.03);fig.savefig(F/(name+'.png'),dpi=180,bbox_inches='tight',pad_inches=.03);plt.close(fig)
 for suffix in ['pdf','png']:shutil.copy2(F/(name+'.'+suffix),O/'paper_figures'/(name+'.'+suffix))

fig,axs=plt.subplots(3,3,figsize=(7.1,5.6),layout='constrained')
for r,cid in enumerate(['C01','C02','C03']):
 for j,label in enumerate(['H0','Full_s2','NoReason_s2']):panel(axs[r,j],cid,label,title=f"{cid} / {label}: {'PASS' if variant(cid,label)['native_success'] else 'FAIL'}")
save(fig,'paired_ablation')
fig,axs=plt.subplots(3,4,figsize=(7.1,4.9),layout='constrained')
for r,cid in enumerate(['C05','C06','C07']):
 panel(axs[r,0],cid,'Full_s2_r1','initial',f'{cid}: matched initial state')
 for j in range(1,4):
  v=variant(cid,f'Full_s2_r{j}');label=f"r{j}: {'PASS' if v['native_success'] else 'FAIL'}, {v['action_count']} calls"
  if cid=='C07' and j==3:label='r3: native PASS / audit FAIL'
  panel(axs[r,j],cid,f'Full_s2_r{j}',title=label)
save(fig,'search_rounds')
fig=plt.figure(figsize=(7.1,3.7),layout='constrained');gs=fig.add_gridspec(2,5,height_ratios=[1.2,1])
for j,label in enumerate(['H0','r02_T0','r09_T0','r23_T0','r34_T1']):panel(fig.add_subplot(gs[0,j]),'C10',label,title=f"{label}\n{'PASS' if variant('C10',label)['native_success'] else 'FAIL'}")
ax=fig.add_subplot(gs[1,:]);tl=rd(O/'RSI_scene1402001_all_executed_candidates.json')
for slot,marker in [('T0','o'),('T1','s'),('T2','^')]:
 d=[x for x in tl if x['slot']==slot];ax.scatter([x['round'] for x in d],[int(x['native_success']) for x in d],s=22,marker=marker,label=slot,alpha=.8)
ax.set(xlim=(0,65),ylim=(-.25,1.35),yticks=[0,1],yticklabels=['Native fail','Native pass'],xlabel='RSI round (only executed candidates shown; gaps are not failures)');ax.legend(ncols=3,fontsize=7,loc='upper right');ax.grid(axis='x',alpha=.15);ax.annotate('first local pass: r9/T0',(9,1),(15,1.17),fontsize=7,arrowprops={'arrowstyle':'->','lw':.6})
save(fig,'rsi_late_repair')
fig,axs=plt.subplots(2,3,figsize=(7.1,3.9),layout='constrained')
for r,cid in enumerate(['C15','C16']):
 panel(axs[r,0],cid,'Base_H0','initial',f'{cid}: matched initial state');panel(axs[r,1],cid,'Base_H0');panel(axs[r,2],cid,'SFT_H0')
save(fig,'initial_sft')
fig=plt.figure(figsize=(7.1,3.8),layout='constrained');gs=fig.add_gridspec(2,3,height_ratios=[1.25,1])
for j in range(1,4):panel(fig.add_subplot(gs[0,j-1]),'C07',f'Full_s2_r{j}',title=f"C07 / r{j}: {variant('C07',f'Full_s2_r{j}')['hold_native_passes']}/31 hold passes")
ax=fig.add_subplot(gs[1,:])
for n,color in [(1,'#0072B2'),(2,'#777777'),(3,'#D55E00')]:
 v=variant('C07',f'Full_s2_r{n}');p=S/v['source'].removeprefix('/data2/r1/');h=rd(p/'post_terminal_hold.json');ys=[int(x['original_success']) for x in h];ax.plot(range(31),[y+(n-2)*.025 for y in ys],'.-',lw=1,color=color,label=f'r{n}: {sum(ys)}/31')
ax.set(xlabel='Recorded post-terminal sample index (31 samples of one episode)',yticks=[0,1],yticklabels=['Native fail','Native pass'],ylim=(-.13,1.18));ax.legend(ncols=3,loc='upper center',fontsize=7);ax.grid(alpha=.12)
save(fig,'temporal_audit')
fig,axs=plt.subplots(3,3,figsize=(7.1,5.6),layout='constrained')
for r,(cid,labels) in enumerate([('C13',['native_H0','identity','observe_demo']),('C14',['H0','recursive_r02','recursive_r06']),('C19',['baseline','baseline','finetuned'])]):
 for j,label in enumerate(labels):panel(axs[r,j],cid,label,'initial' if cid=='C19' and j==0 else 'endpoint',title=f'{cid} / '+('initial' if cid=='C19' and j==0 else label))
save(fig,'controls_and_regressions')

# Standalone atlas: 20 scene groups, 65 executions. Observation panels are not synthetic scene renders.
with PdfPages(O/'CASE_ATLAS.pdf') as pdf:
 for c in cs:
  for start in range(0,len(c['variants']),4):
   vs=c['variants'][start:start+4];fig=plt.figure(figsize=(11.7,8.3));gs=fig.add_gridspec(len(vs),4,left=.17,right=.99,top=.86,bottom=.20,hspace=.35,wspace=.02)
   fig.text(.02,.96,f"{c['id']} | {c['title']} | seed {c['seed']}",fontsize=15,weight='bold');fig.text(.02,.915,en[c['id']],fontsize=9)
   for ri,v in enumerate(vs):
    for j,f in enumerate(['initial','pre_critical','post_critical','endpoint']):
     ax=fig.add_subplot(gs[ri,j]);ax.imshow(Image.open(O/c['id']/v['label']/(f+'.png')));ax.axis('off');ax.set_title(f"obs index {v['frames'][j]['observation_index_zero_based']}"+(' / last recorded' if j==3 else ''),fontsize=8)
    y=.86-(ri+.4)*(.66/len(vs));fig.text(.02,y,textwrap.fill(v['label'],22)+f"\nNative: {v['native_success']}\nPredicate: {v['predicate_verdict']}\nCalls: {v['action_count']}\nFailed calls: {v['failed_calls']}\nHold: {v['hold_native_passes']}/{v['hold_frames']}",fontsize=9,va='top')
   foot='Five initial files match within this scene. Legacy execution GPU/version differences remain in evidence. These are retrospective selected cases, not an unbiased rate estimate. Panels are original policy observations; intermediate panels are representative, not certified pre/post-command timestamps. Last observation is not the post-hold state. No new blinded labels, RFT eligibility approval, or physical-robot trial is asserted.'
   fig.text(.02,.13,textwrap.fill(foot,160),fontsize=8,va='top');fig.text(.02,.035,'Exact sources, actions, programs, predicate logs, GPU bindings and SHA256 are in the per-case folders.',fontsize=9);pdf.savefig(fig);plt.close(fig)

lines=['# 20组真实案例与论文使用说明','共20个场景、65条物理执行轨迹；每条提供4幅原始模型观测（260幅，某些短轨迹槽位会重复同一源图）、初始深度、动作与谓词证据。没有为了本图重跑实验。案例经过事后选择，不能把其中成功比例当实验SR。','## 优先看哪几组','- 正文：C05–C07跨轮修复及退化；C10第9轮局部成功与64轮时间线；C01–C03完整组/消融组对照；C15–C16初始SFT；C07时间保持审计。','- 补充：C04成本；C08无推理暂时收益；C09/C11跨任务交换；C12无效新颖；C13手写正对照；C14扩大接口仍失败；C17手写组件；C18/C19外部SFT得失；C20评价规格缺口。','- `CASE_ATLAS.pdf`是全部案例图册；`paper_figures/`是直接可用的矢量PDF和预览PNG。','## 证据边界','Full_s2、NoReason_s2、H2/H3/H4是历史条件名，不能自动对应理想论文中的同名新实验。r6开发轮使用过跨GPU复用；五份初态文件一致不消除硬件、版本和后续模型分支差异。候选实现了多个修改时，不能将成功归于单一hook。','接触值是各历史结果中的存量指标，不是本次独立全物理轨迹重算。RSI旧0.5mm门槛仅解释当时选择，不代表建议继续采用未标定阈值。','同一场景31个保持采样不是31个独立试验。程序不同但动作相同不能当新能力。原生成功不等于合格示范或训练有效。','图片文件名pre_critical/post_critical沿用提取槽位，具体时间对应未独立校准；请按FRAME_MANIFEST观测索引使用，勿标为精确动作前后。原始调用顺序及返回在ACTIONS.tsv。','未找到能够补齐等量自采样RFT、干净OOD、独立盲审标签/混淆矩阵、外部系统公平比较、真机验证的真实案例；这些仍不能从理想表格倒推为已完成。','## 全部案例','|ID|类别|主要观察|','|---|---|---|']
for c in cs:lines.append(f"|{c['id']}|{notes[c['id']][0]}|{notes[c['id']][1]}|")
(O/'README.zh.md').write_text('\n\n'.join(lines),encoding='utf-8')
coverage='''# 论文比较与真实案例覆盖

|论文比较/主张|真实案例|可支持的范围|仍缺什么|
|---|---|---|---|
|初始Base→SFT、固定H0|C15,C16|两个历史配对场景的行为改善|不能代替理想210场统计或教师比较|
|固定学生换工具|C01–C04,C17|局部恢复、成本变化、组件作用|完整冻结新测试与完整过程判定|
|多轮搜索、继承与选择|C05–C12|跨轮候选修复、退化、未晋级、行为重复|持续提升及优于等预算restart的证据不足|
|推理/反馈消融|C01–C03,C08|Full与NoReason的真实差异，包含反例|目前不能主张推理模块优势|
|扩大可编辑接口|C13,C14|手写多调用能力正对照、自动搜索失败边界|自动系统可靠利用接口|
|过程/时间验证|C07,C20|短暂native pass、稳定性失败、评价规格遗漏|独立盲审参考、unknown样本、混淆计数|
|外部数据SFT迁移|C18,C19|局部获益与退化并存；完整15任务净退化|不能冒充进化数据RFT或全局提升|
|等尝试预算合格产率|无完整匹配案例|不支持|注册预算、全尝试分母与审核|
|等量数据RFT、撤掉工具|无|不支持|配对训练种子与统一H0终评|
|严格OOD与长序列|无干净排除证据|任务名相似/不同不足以证明OOD|训练/搜索暴露审计和独立评测|
|外部系统公平基线|无|不支持|同权限、同初态、同预算比较|
|Physical Piper|无|不支持|真实相机与硬件执行、复位和干预记录|

正文保留能够解释机制和关键限制的五类图，补充材料容纳全部20组索引及控制/负例。所有红色理想数字继续明确为假设；黑色历史案例不能作为这些数字的样本来源。
'''
(O/'CLAIM_EVIDENCE_MAP.zh.md').write_text(coverage,encoding='utf-8')
shutil.copy2(O/'CLAIM_EVIDENCE_MAP.zh.md',P/'editorial/CASE_COVERAGE_v5.zh.md')
print('Built',len(cs),'cases',sum(len(c['variants']) for c in cs),'executions; figures',len(list(F.glob('*.pdf'))))
