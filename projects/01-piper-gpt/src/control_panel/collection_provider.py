"""Unchanged collection XML provider and SSE transport, with audit/stop hooks."""
import hashlib,json,os,pathlib,time
from faults import StopRequested

def make_provider(cfg,output,stop,event,driver):
    import requests,importlib,types
    from urllib.parse import urlparse
    from guava.llm.providers.openai_compat import OpenAICompatProvider
    from stream_transport import complete_stream_post
    original_post=requests.post;host=urlparse(cfg.llm.base_url).hostname;root=pathlib.Path(output)
    def interruptible_sleep(seconds):
        if stop.wait(seconds):driver.checkpoint();raise StopRequested('用户停止了 API 重试等待')
    # Same retry policy/timing normally; Stop need not wait through backoff.
    importlib.import_module('guava.llm.providers.openai_compat').time=types.SimpleNamespace(sleep=interruptible_sleep,time=time.time,monotonic=time.monotonic)
    def stream_post(url,*a,**kw):
        driver.checkpoint()
        if urlparse(str(url)).hostname==host:return complete_stream_post(original_post,url,*a,**kw)
        return original_post(url,*a,**kw)
    # Isolated worker interpreter only; perception requests use original_post.
    requests.post=stream_post
    class Provider(OpenAICompatProvider):
        def complete(self,messages,tools=None,**kwargs):
            driver.checkpoint();kwargs.pop('temperature',None);kwargs['reasoning_effort']='low';event('thinking',{'decision':sum(m['role']=='assistant' for m in messages)+1});started=time.time()
            (root/'messages.json').write_text(json.dumps(messages,ensure_ascii=False,indent=2),encoding='utf8')
            response=super().complete(messages,tools,**kwargs);driver.checkpoint();choice=response['choices'][0];text=choice['message'].get('content') or ''
            with (root/'public_completions.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps({'at_unix':time.time(),'content':text,'finish_reason':choice.get('finish_reason')},ensure_ascii=False)+'\n')
            with (root/'api_usage.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps({'seconds':time.time()-started,'model':response.get('model'),'usage':response.get('usage'),'requested_max_tokens':kwargs.get('max_tokens'),'response_sha256':hashlib.sha256(text.encode()).hexdigest()})+'\n')
            return response
    return Provider(cfg.llm.base_url,os.environ['GUAVA_API_KEY'],cfg.llm.model)
