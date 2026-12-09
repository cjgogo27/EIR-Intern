from pathlib import Path
import json,re,hashlib,shutil
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image
R=Path('E:/CVPR/cvpr2027_comparison_v5_20261108');A=R/'case_library';O=A/'deliverable';S=A/'source';P=R/'paper';rd=lambda p:json.loads(p.read_text(encoding='utf-8'));cs=rd(O/'CASE_AUDIT.json');allmatches=[]
for c in cs:
 for v in c['variants']:
  p=S/v['source'].removeprefix('/data2/r1/');tr=list((p/'native/trajectories').glob('*.json'));acts=rd(p/'actions.json');found=[]
  if not tr:continue
  t=rd(tr[0]);msgs=t.get('conversations',[]);images=t.get('images',[]);n=0;mapped={}
  for i,m in enumerate(msgs):
   count=m.get('value','').count('<image>');mapped[i]=images[n:n+count];n+=count
  if n!=len(images):continue
  action_cursor=0
  for i,m in enumerate(msgs):
   mt=re.search(r'<tool_call>(.*?)</tool_call>',m.get('value',''),re.S)
   if not mt:continue
   try:call=json.loads(mt[1])
   except (ValueError,TypeError):continue
   matches=[k for k in range(action_cursor,len(acts)) if acts[k].get('tool')==call.get('name') and acts[k].get('arguments')==call.get('arguments')]
   if not matches:continue
   k=matches[0];action_cursor=k+1
   bef=next((mapped[j][-1] for j in range(i-1,-1,-1) if mapped[j]),None)
   aft=next((mapped[j][0] for j in range(i+1,len(msgs)) if mapped[j]),None)
   if bef and aft:found.append({'action_index':k+1,'provider_call':acts[k].get('provider_call'),'conversation_index':i,'emitted_call':call,'recorded_action':acts[k],'before_path':bef,'after_path':aft,'alignment':'Nearest original image-bearing conversation messages before and after an exactly matched emitted tool name/arguments; internal multiple calls may share this interval.'})
  if not found:continue
  chosen=next((x for x in reversed(found) if x['emitted_call']['name']=='grasp' and x['recorded_action'].get('ok')),found[len(found)//2]);dest=O/c['id']/v['label']/'matched_command';dest.mkdir(exist_ok=True)
  for role in ['before','after']:
   sp=S/chosen[role+'_path'].removeprefix('/data2/r1/')
   if not sp.exists():sp=p/'native/images'/Path(chosen[role+'_path']).name
   assert sp.exists(),sp
   shutil.copy2(sp,dest/(role+'.png'));chosen[role+'_sha256']=hashlib.sha256(sp.read_bytes()).hexdigest()
  chosen['case']=c['id'];chosen['variant']=v['label'];allmatches.append(chosen)
  (dest/'alignment.json').write_text(json.dumps(chosen,indent=2),encoding='utf-8');(dest/'all_command_image_links.json').write_text(json.dumps(found,indent=2),encoding='utf-8')
(O/'MATCHED_COMMAND_FRAMES.json').write_text(json.dumps(allmatches,indent=2),encoding='utf-8')
# Most direct mechanism panel: exact proposed program, activated event, command, endpoint audit.
c=cs[4];v=c['variants'][1];p=S/v['source'].removeprefix('/data2/r1/');m=next(x for x in allmatches if x['case']=='C05' and x['variant']=='Full_s2_r2');ev=rd(p/'candidate_events.json');wait=[e for e in ev if e.get('kind')=='pre_grasp_settle'];print('WAIT',wait)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'pdf.fonttype':42,'ps.fonttype':42})
fig=plt.figure(figsize=(7.1,3.6),layout='constrained');gs=fig.add_gridspec(2,4,height_ratios=[1.5,1])
for j,(im,title) in enumerate([(O/'C05/Full_s2_r2/initial.png','Initial RGB observation'),(None,'Initial depth (metres)'),(O/'C05/Full_s2_r2/matched_command/before.png',f"Before matched grasp #{m['action_index']}"),(O/'C05/Full_s2_r2/endpoint.png','Last observation: cube lifted')]):
 ax=fig.add_subplot(gs[0,j]);ax.axis('off');ax.set_title(title,fontsize=7.4)
 if im:ax.imshow(Image.open(im))
 else:
  d=np.load(O/'C05/initial_depth.npy');d=np.squeeze(d);finite=d[np.isfinite(d)&(d>0)];lo,hi=np.percentile(finite,[2,98]);z=ax.imshow(np.ma.masked_invalid(d),cmap='viridis',vmin=lo,vmax=hi);fig.colorbar(z,ax=ax,fraction=.04,pad=.01).ax.tick_params(labelsize=6)
texts=[('Proposed edit','if tool == grasp:\n  pre_grasp_settle = 5\n  clearance = 0.08\n  z_offset = 0.01'),('Actually executed','2 pre-grasp settle events\n5 steps each\nNot every proposed field\nis an activated operation'),('Emitted command',f"grasp({m['emitted_call']['arguments'].get('target_name','')!r})\nThen lift via move()\nRecorded action index: {m['action_index']}"),('Recorded evidence','Native: pass\nHold: 31/31 pass\n14 actions; 1 failed call\nTraining approval: absent')]
for j,(head,txt) in enumerate(texts):
 ax=fig.add_subplot(gs[1,j]);ax.axis('off');ax.text(0,.94,head,fontsize=8,weight='bold',va='top');ax.text(0,.72,txt,fontsize=7.3,va='top',linespacing=1.5)
for suffix in ['pdf','png']:
 out=P/'figures/cases_v5'/('evidence_chain.'+suffix);fig.savefig(out,bbox_inches='tight',pad_inches=.03,dpi=180);shutil.copy2(out,O/'paper_figures'/out.name)
plt.close(fig)
(O/'MATCHED_COMMAND_README.zh.md').write_text(f'''# 精确消息配对的补充关键帧

已对{len(allmatches)}条执行的原始conversations、images列表和actions进行精确工具名/参数匹配。每条variant下matched_command/before.png与after.png是该模型调用前后最近的原始图像消息；alignment.json给出调用、原始文件、消息索引和SHA。它们比四槽图册中的代表性中间帧有更明确的语义。

多次内部工具调用可能发生在同一个模型提案间隔内，不能把after图像说成每个内部动作的独立瞬间。完整匹配清单all_command_image_links.json可定位其他关键动作。未经改动的四槽图册继续按观测索引阅读，正文evidence_chain专门使用经匹配的C05第13次grasp之前图像。
''',encoding='utf-8')
print('Matched executions',len(allmatches),'figure action',m['action_index'],m['emitted_call'])
