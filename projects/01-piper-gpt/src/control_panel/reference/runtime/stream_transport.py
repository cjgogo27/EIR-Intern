"""Aggregate OpenAI Chat SSE to the same complete-response object used by Guava."""
import json,time
import requests

class StreamIncomplete(requests.exceptions.ConnectionError):
    pass

def assemble_sse(lines):
    result={'object':'chat.completion','choices':[]}; choices={};pending=[];done=False;first_event=None
    def consume(raw):
        nonlocal done,first_event
        if not raw:return
        if raw=='[DONE]':done=True;return
        if first_event is None:first_event=time.time()
        data=json.loads(raw)
        if data.get('error'):raise RuntimeError('Provider returned an SSE error; response details withheld')
        for key in ['id','model','created','system_fingerprint','usage']:
            if data.get(key) is not None:result[key]=data[key]
        for item in data.get('choices',[]):
            idx=item.get('index',0);out=choices.setdefault(idx,{'index':idx,'message':{'role':'assistant','content':''},'finish_reason':None,'_tools':{}});msg=out['message'];delta=item.get('delta') or {}
            if delta.get('role'):msg['role']=delta['role']
            for key in ['content','reasoning_content','refusal']:
                if delta.get(key) is not None:
                    if not isinstance(delta[key],str):raise ValueError('Unsupported non-text streaming delta')
                    msg[key]=msg.get(key,'')+delta[key]
            for tool in delta.get('tool_calls') or []:
                ti=tool.get('index',0);t=out['_tools'].setdefault(ti,{'id':'','type':'function','function':{'name':'','arguments':''}})
                if tool.get('id'):t['id']+=tool['id']
                if tool.get('type'):t['type']=tool['type']
                for key in ['name','arguments']:
                    if (tool.get('function') or {}).get(key):t['function'][key]+=tool['function'][key]
            if delta.get('function_call'):
                f=msg.setdefault('function_call',{'name':'','arguments':''})
                for key in ['name','arguments']:f[key]+=delta['function_call'].get(key,'')
            if item.get('finish_reason') is not None:out['finish_reason']=item['finish_reason']
            if item.get('logprobs') is not None:out['logprobs']=item['logprobs']
    for raw in lines:
        line=raw.decode('utf8') if isinstance(raw,bytes) else raw
        if line=='':
            if pending:consume('\n'.join(pending));pending=[]
            if done:break
        elif line.startswith('data:'):pending.append(line[5:].lstrip(' '))
    if pending and not done:consume('\n'.join(pending))
    if not done or not choices or any(c['finish_reason'] is None for c in choices.values()):raise StreamIncomplete('Stream ended before completion sentinel or final finish_reason')
    for idx in sorted(choices):
        c=choices[idx];ts=c.pop('_tools')
        if ts:c['message']['tool_calls']=[ts[i] for i in sorted(ts)]
        result['choices'].append(c)
    return result,first_event

def complete_stream_post(post,url,*args,**kwargs):
    payload=dict(kwargs['json']);payload['stream']=True;payload['stream_options']={'include_usage':True}
    kwargs=dict(kwargs,json=payload,stream=True)
    response=post(url,*args,**kwargs)
    if response.status_code!=200:return response
    try:
        assembled,first=assemble_sse(response.iter_lines())
        response._content=json.dumps(assembled,ensure_ascii=False).encode('utf8');response._content_consumed=True;response.encoding='utf-8'
        response._piper_stream_first_event_unix=first
        return response
    finally:response.close()
