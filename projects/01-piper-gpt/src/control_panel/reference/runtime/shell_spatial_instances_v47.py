"""Shell-only spatial instance selection from current SAM masks; no simulator object state."""
import base64,io,re,hashlib,numpy as np,requests
from PIL import Image
from scipy.ndimage import label

def candidates(payload):
 out=[]
 for item in sorted(payload,key=lambda x:x.get('score',0),reverse=True):
  if float(item.get('score',0))<.15:continue
  mask=np.asarray(item['mask'],bool);labs,n=label(mask,np.ones((3,3)));sizes=np.bincount(labs.ravel());sizes[0]=0
  if not n or sizes.max()<100 or sizes.max()<.90*mask.sum():continue
  mask=labs==sizes.argmax()
  if any((mask&old['mask']).sum()/min(mask.sum(),old['mask'].sum())>.8 for old in out):continue
  y,x=np.where(mask);out.append({'mask':mask,'score':float(item['score']),'x':float(x.mean()),'bounds':[int(x.min()),int(y.min()),int(x.max()),int(y.max())]})
 return sorted(out,key=lambda x:x['x'])

def install():
 from guava.collection import rollout
 old=rollout.configure_context
 def configured(*args,**kwargs):
  v=list(old(*args,**kwargs));ctx=v[0]
  if v[5]['task_key']!='shell_game':return tuple(v)
  previous=ctx.perception.get_mask;cache={}
  def get_mask(prompt,rgb):
   s=prompt.lower();match=re.search(r'\b(leftmost|middle|rightmost)\b',s)
   if 'cup' not in s or not match:return previous(prompt,rgb)
   key=hashlib.sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest()
   if key not in cache:
    buf=io.BytesIO();Image.fromarray(rgb).save(buf,format='PNG')
    response=requests.post(ctx.perception.url+'/segment',json={'image_b64':base64.b64encode(buf.getvalue()).decode(),'text_prompt':'green cup','top_k':8},timeout=30);response.raise_for_status();cache.clear();cache[key]=candidates(response.json().get('masks',[]))
   choices=cache[key];word=match.group(1)
   if len(choices)<2:raise RuntimeError('Insufficient distinct visible cups for spatial selection; clear view and observe')
   if word=='middle' and len(choices)!=3:raise RuntimeError('Middle cup ambiguous without three distinct visible instances')
   selected=choices[0 if word=='leftmost' else -1 if word=='rightmost' else 1]
   ctx._last_cup_instance_selection={'query':prompt,'frame_hash':key,'visible_count':len(choices),'selected_pixel_x':selected['x'],'candidates':[{k:x[k] for k in ('x','score','bounds')} for x in choices]}
   return selected['mask'].copy()
  ctx.perception.get_mask=get_mask
  v[2]+='\nCup spatial words refer to separate visible instances in the CURRENT image, sorted by image horizontal position. Moving a cup changes this ordering. Reobserve after each move; never equate cup1/2/3 with a simulator identity. Occluded cups or insufficient instances require a clearer view.'
  v[5]['cup_selection_revision']='SAM8-distinct-current-image-v47';return tuple(v)
 rollout.configure_context=configured
