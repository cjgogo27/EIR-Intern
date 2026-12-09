"""Exercise deployed vision HTTP APIs using the bundled SAM3 truck photograph."""
import argparse, base64, io, json, time
from pathlib import Path
import numpy as np
from PIL import Image
import requests

parser=argparse.ArgumentParser()
parser.add_argument('service',choices=['sam3','qwen'])
args=parser.parse_args()
root=Path(__file__).resolve().parents[2]
output=Path(__file__).resolve().parent
img=Image.open(root/'.local/vendor/sam3/assets/images/truck.jpg').convert('RGB')
img.thumbnail((1000,1000))
start=time.monotonic()
session=requests.Session();session.trust_env=False
if args.service=='sam3':
    health=session.get('http://127.0.0.1:6767/health',timeout=15)
    health.raise_for_status()
    buf=io.BytesIO();np.save(buf,np.asarray(img,dtype=np.uint8))
    response=session.post('http://127.0.0.1:6767/segment',json={
        'text':'truck','image_b64':base64.b64encode(buf.getvalue()).decode(),
        'score_threshold':0.2},timeout=240)
    response.raise_for_status();result=response.json()
    mask=np.load(io.BytesIO(base64.b64decode(result.pop('mask_b64'))),allow_pickle=False)
    assert mask.shape==(img.height,img.width)
    assert int(mask.sum())==result['mask_area']>0
    assert 0.1 < mask.mean() < 0.8
    np.save(output/'sam3-truck-mask.npy',mask)
    result.update(health=health.json(),mask_shape=list(mask.shape),mask_fraction=float(mask.mean()))
else:
    models=session.get('http://127.0.0.1:8402/v1/models',timeout=15)
    models.raise_for_status()
    buf=io.BytesIO();img.save(buf,format='JPEG')
    response=session.post('http://127.0.0.1:8402/v1/chat/completions',json={
        'model':'Qwen3-VL-8B-Instruct-FP8','max_tokens':120,'temperature':0,
        'messages':[{'role':'user','content':[
            {'type':'text','text':'Describe the main vehicle and its color in one sentence.'},
            {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()}}
        ]}]},timeout=240)
    response.raise_for_status();result=response.json()
    assert result['choices'][0]['message']['content'].strip()
result.update(elapsed_seconds=round(time.monotonic()-start,2),
              input_image='.local/vendor/sam3/assets/images/truck.jpg',
              image_size=list(img.size),hardware_accessed=False)
(output/(args.service+'-inference.json')).write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
