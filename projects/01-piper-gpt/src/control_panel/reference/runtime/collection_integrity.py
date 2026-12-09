"""Collection quota completeness only; never constitutes final approval."""
import json,pathlib,re

def inspect(result,out):
 errors=[]
 if result.get('status')!='recorded' or not result.get('original_success'):return False,['not_original_success_recorded']
 try:
  p=pathlib.Path(result['native_path']);raw=json.loads(p.read_text());con=raw['conversations']
  md=raw['metadata'];md=json.loads(md) if isinstance(md,str) else md
  if not isinstance(md,dict):errors.append('metadata_invalid')
  if not con or con[-1]['from']!='gpt' or re.sub(r'<think>.*?</think>','',con[-1]['value'],flags=re.S).strip() not in ('Task complete.','Task failed.'):errors.append('missing_terminal')
  if not raw['images'] or not all(pathlib.Path(x).is_file() for x in raw['images']):errors.append('missing_images')
  if not all(type(x.get('loss')) is bool for x in con if x['from']=='gpt'):errors.append('missing_loss_mask')
  if pathlib.Path(result['video_path']).stat().st_size<=1000:errors.append('missing_video')
  if not (pathlib.Path(out)/'physical_state.jsonl.gz').is_file():errors.append('missing_physics')
 except Exception as exc:errors.append(type(exc).__name__)
 return not errors,errors
