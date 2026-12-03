import json, os, time, base64, urllib.request as u, urllib.parse as q, urllib.error, re
from pathlib import Path
from pydantic import BaseModel, Field
from queue_store import connect
class Profile(BaseModel):
    provider:str="custom"
    name:str='Custom provider'
    endpoint:str
    model:str=''
    auth:str='bearer'
    auth_field:str='x-api-key'
    api_key:str=''
    method:str='POST'
    body:str='{"model":"{{model}}","prompt":"{{prompt}}","width":"{{width}}","height":"{{height}}"}'
    response:str='base64'
    image_path:str='data[0].b64_json'
    usage_path:str='usage'
    cost_path:str=''
    poll_path:str=''
    poll_status:str=''
    poll_success:str='Ready'
    poll_failure:str='Error'
    poll_image_path:str=''
    timeout:int=Field(180,ge=5,le=600)
    authorized:bool=False
    estimate:float|None=Field(None,ge=0)
    budget:float=Field(0,ge=0)
def load(pid):
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_profiles (pid TEXT PRIMARY KEY, data TEXT)')
        row=c.execute('SELECT data FROM ai_profiles WHERE pid=?',(pid,)).fetchone()
    if not row:return None
    d=json.loads(row[0]); d['api_key']=unseal(d.get('api_key',''))
    if d.get('provider','custom')!='custom':d['api_key']=credential(d['provider'])
    return Profile(**d)
def save(pid,p):
    old=load(pid)
    if not p.api_key and old and old.provider==p.provider and old.endpoint==p.endpoint:p.api_key=old.api_key
    if p.provider!='custom':
        if p.api_key:store_credential(p.provider,p.api_key)
        p.api_key='' 
    if q.urlsplit(p.endpoint).scheme not in ('http','https') or not q.urlsplit(p.endpoint).hostname:raise ValueError('HTTP(S) endpoint required')
    if p.method not in ('GET','POST') or p.auth not in ('none','bearer','header','query') or p.response not in ('base64','binary','url'):raise ValueError('Unsupported protocol setting')
    if p.method=='POST':json.loads(p.body)
    with connect() as c:c.execute('INSERT OR REPLACE INTO ai_profiles VALUES (?,?)',(pid,json.dumps(dict(p.model_dump(),api_key=seal(p.api_key)))))
def public(p):
    return dict(p.model_dump(exclude={'api_key'}),has_key=bool(p.api_key)) if p else None
def history(pid):
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_usage (pid TEXT, data TEXT)')
        return [json.loads(r[0]) for r in c.execute('SELECT data FROM ai_usage WHERE pid=? ORDER BY rowid DESC',(pid,))]
def record(pid,r):
    history(pid)
    with connect() as c:c.execute('INSERT INTO ai_usage VALUES (?,?)',(pid,json.dumps(r)))
def path(obj,s):
    if not s:return None
    try:
        for k in re.sub(r'\[(\d+)\]',r'.\1',s).split('.'):obj=obj[int(k)] if isinstance(obj,list) else obj[k]
        return obj
    except (KeyError,IndexError,TypeError,ValueError):return None
class NoRedirect(u.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=u.build_opener(NoRedirect())
def read(req,timeout):
    with opener.open(req,timeout=timeout) as r:
        data=r.read(25*1024*1024+1)
        if len(data)>25*1024*1024:raise ValueError('Response too large')
        return data,r.status
def checked_profile(pid,e):
    p=load(pid)
    override=get_override(pid,f'{pid}.{e.scene:02}.{e.image:02}')
    if override and p:
        p=standard(override['provider'],override['model'],p);p.estimate=override['estimate']
    if not p or not p.authorized:raise RuntimeError('Configure provider and explicitly authorize requests')
    if p.auth!='none' and not p.api_key:raise RuntimeError('API key missing')
    if p.estimate is None:raise RuntimeError('Set estimated request cost before generation')
    if p.budget==0 and p.estimate!=0:raise RuntimeError('Zero budget requires verified free usage and zero estimate')
    return p
def check_budget(pid,entries):
    spent=sum(max(r.get('estimate') or 0,r.get('cost') or 0) for r in history(pid))
    for e in entries:
        p=checked_profile(pid,e)
        spent+=p.estimate
        if spent>p.budget+1e-9:raise RuntimeError('Project estimated budget exhausted')
def fetch(pid,e,ratio):
    p=checked_profile(pid,e);check_budget(pid,[e])
    w,h=(1024,576) if ratio=='16:9' else (576,1024)
    vals=dict(prompt=e.imagePrompt,model=p.model,width=w,height=h,aspectRatio=ratio,scene=e.scene,image=e.image,videoId=pid)
    def sub(s,url=False):return re.sub(r'\{\{(\w+)\}\}',lambda m:q.quote(str(vals[m[1]]),safe='') if url else str(vals[m[1]]),s)
    def walk(x):
        if isinstance(x,str):
            m=re.fullmatch(r'\{\{(\w+)\}\}',x);return vals[m[1]] if m else sub(x)
        if isinstance(x,list):return [walk(y) for y in x]
        if isinstance(x,dict):return {k:walk(v) for k,v in x.items()}
        return x
    url=sub(p.endpoint,True);headers={'Content-Type':'application/json'}
    if p.auth=='bearer':headers['Authorization']='Bearer '+p.api_key
    elif p.auth=='header':headers[p.auth_field]=p.api_key
    elif p.auth=='query':url+=('&' if '?' in url else '?')+q.urlencode({p.auth_field:p.api_key})
    body=json.dumps(walk(json.loads(p.body))).encode() if p.method=='POST' else None
    r=dict(provider=p.name,model=p.model,image=f'{pid}.{e.scene:02}.{e.image:02}',time=time.time(),estimate=p.estimate,cost=None,usage=None,status='failed');start=time.monotonic()
    try:
        data,code=read(u.Request(url,data=body,headers=headers,method=p.method),p.timeout);r['http']=code
        if p.response!='binary':
            obj=json.loads(data)
            if p.poll_path:
                poll=path(obj,p.poll_path);deadline=time.monotonic()+p.timeout
                if not isinstance(poll,str) or q.urlsplit(poll).netloc!=q.urlsplit(url).netloc:raise ValueError('Invalid polling URL')
                while time.monotonic()<deadline:
                    time.sleep(2);raw,_=read(u.Request(poll,headers=headers),min(30,p.timeout));obj=json.loads(raw);state=path(obj,p.poll_status)
                    if state==p.poll_success:break
                    if state==p.poll_failure:raise ValueError('Provider job failed')
                else:raise ValueError('Polling timed out')
            r['usage']=path(obj,p.usage_path);cost=path(obj,p.cost_path)
            if isinstance(cost,(int,float)) and cost>=0:r['cost']=cost
            value=path(obj,p.poll_image_path or p.image_path)
            if isinstance(value,str) and value.startswith('data:image/'):value=value.split(',',1)[1]
            if p.response=='base64':data=base64.b64decode(value,validate=True)
            else:
                if q.urlsplit(value).scheme not in ('http','https'):raise ValueError('Invalid image URL')
                data,_=read(u.Request(value),p.timeout)
        r['status']='received';return data
    except urllib.error.HTTPError as exc:r['http']=exc.code;r['retry_after']=exc.headers.get('Retry-After');raise RuntimeError(f'Provider HTTP {exc.code}; batch stopped') from None
    except Exception:raise RuntimeError('Provider request or response mapping failed; batch stopped') from None
    finally:
        r['seconds']=round(time.monotonic()-start,2);record(pid,r)

# Local encryption key is separate from the SQLite database. Back up both securely.
from cryptography.fernet import Fernet
from queue_store import DB

def cipher():
    f=DB.parent/'provider.key';f.parent.mkdir(parents=True,exist_ok=True)
    try:
        fd=os.open(f,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as out:out.write(Fernet.generate_key())
    except FileExistsError:pass
    return Fernet(f.read_bytes())
def seal(v):return 'enc:'+cipher().encrypt(v.encode()).decode() if v else ''
def unseal(v):return cipher().decrypt(v[4:].encode()).decode() if v.startswith('enc:') else v
def credential(k):
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_credentials (id TEXT PRIMARY KEY, secret TEXT)');r=c.execute('SELECT secret FROM ai_credentials WHERE id=?',(k,)).fetchone()
    return unseal(r[0]) if r else ''
def store_credential(k,v):
    credential(k)
    with connect() as c:c.execute('INSERT OR REPLACE INTO ai_credentials VALUES (?,?)',(k,seal(v)))
def migrate():
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_profiles (pid TEXT PRIMARY KEY,data TEXT)')
        for pid,raw in c.execute('SELECT pid,data FROM ai_profiles').fetchall():
            d=json.loads(raw);v=d.get('api_key','')
            if v and not v.startswith('enc:'):
                d['api_key']=seal(v);c.execute('UPDATE ai_profiles SET data=? WHERE pid=?',(json.dumps(d),pid))
# Curated starter models; availability depends on account and provider.
CAT={
 'openai':dict(name='OpenAI',endpoint='https://api.openai.com/v1/images/generations',model='gpt-image-1',body=json.dumps({'model':'{{model}}','prompt':'{{prompt}}','size':'auto','n':1})),
 'gemini':dict(name='Google Gemini',endpoint='https://generativelanguage.googleapis.com/v1beta/models/{{model}}:generateContent',model='gemini-2.5-flash-image',auth='header',auth_field='x-goog-api-key',body=json.dumps({'contents':[{'parts':[{'text':'{{prompt}}'}]}],'generationConfig':{'responseModalities':['IMAGE']}}),image_path='candidates[0].content.parts[0].inlineData.data',usage_path='usageMetadata'),
 'pollinations':dict(name='Pollinations',endpoint='https://gen.pollinations.ai/image/{{prompt}}?model={{model}}&width={{width}}&height={{height}}&nologo=true',model='flux',method='GET',response='binary'),
 'huggingface':dict(name='Hugging Face',endpoint='https://router.huggingface.co/hf-inference/models/{{model}}',model='black-forest-labs/FLUX.1-schnell',body=json.dumps({'inputs':'{{prompt}}'}),response='binary'),
 'together':dict(name='Together AI',endpoint='https://api.together.xyz/v1/images/generations',model='black-forest-labs/FLUX.1-schnell',body=json.dumps({'model':'{{model}}','prompt':'{{prompt}}','width':'{{width}}','height':'{{height}}','response_format':'base64'})),
 'deepinfra':dict(name='DeepInfra',endpoint='https://api.deepinfra.com/v1/openai/images/generations',model='black-forest-labs/FLUX-1-schnell',body=json.dumps({'model':'{{model}}','prompt':'{{prompt}}','response_format':'b64_json'})),
 'siliconflow':dict(name='SiliconFlow',endpoint='https://api.siliconflow.com/v1/images/generations',model='black-forest-labs/FLUX.1-schnell',body=json.dumps({'model':'{{model}}','prompt':'{{prompt}}'}),response='url',image_path='images[0].url'),
 'bfl':dict(name='Black Forest Labs',endpoint='https://api.bfl.ai/v1/{{model}}',model='flux-pro-1.1',auth='header',auth_field='x-key',body=json.dumps({'prompt':'{{prompt}}','width':'{{width}}','height':'{{height}}'}),response='url',poll_path='polling_url',poll_status='status',poll_image_path='result.sample'),
 'local':dict(name='Stable Diffusion WebUI (local)',endpoint='http://host.docker.internal:7860/sdapi/v1/txt2img',model='',auth='none',body=json.dumps({'prompt':'{{prompt}}','width':'{{width}}','height':'{{height}}'}),image_path='images[0]'),
}
def standard(k,model,base):
    if k not in CAT:raise ValueError('Unknown built-in provider')
    d=dict(CAT[k]);d['model']=model or d['model'];return Profile(**d,provider=k,api_key=credential(k),authorized=base.authorized,estimate=base.estimate,budget=base.budget,timeout=base.timeout)
def get_override(pid,key):
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_overrides (pid TEXT,key TEXT,data TEXT,PRIMARY KEY(pid,key))');r=c.execute('SELECT data FROM ai_overrides WHERE pid=? AND key=?',(pid,key)).fetchone()
    return json.loads(r[0]) if r else None
def set_override(pid,key,d):
    get_override(pid,key)
    with connect() as c:
        if d:c.execute('INSERT OR REPLACE INTO ai_overrides VALUES (?,?,?)',(pid,key,json.dumps(d)))
        else:c.execute('DELETE FROM ai_overrides WHERE pid=? AND key=?',(pid,key))
def all_usage():
    history('')
    with connect() as c:return [dict(json.loads(r[1]),project=r[0]) for r in c.execute('SELECT pid,data FROM ai_usage ORDER BY rowid DESC')]

# Discovery is read-only. Public catalogues do not prove generation entitlement.
import hashlib
DISCOVERY={
 'openai':'https://api.openai.com/v1/models',
 'gemini':'https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000',
 'pollinations':'https://gen.pollinations.ai/image/models',
 'together':'https://api.together.xyz/v1/models',
 'deepinfra':'https://api.deepinfra.com/v1/openai/models',
 'siliconflow':'https://api.siliconflow.com/v1/models?type=image',
}
_model_cache={}
def discover(k,refresh=False):
    if k not in CAT:raise ValueError('Unknown provider')
    key=credential(k); cfg=CAT[k]; auth=cfg.get('auth','bearer')
    if auth!='none' and not key: return dict(models=[],source='none',message='Save API key first')
    ck=(k,hashlib.sha256(key.encode()).hexdigest())
    if not refresh and ck in _model_cache and time.monotonic()-_model_cache[ck][0]<300:return _model_cache[ck][1]
    fallback=dict(models=[dict(id=cfg['model'],name=cfg['model'],access='unknown')] if cfg['model'] else [],source='catalogue',message='Live discovery unsupported for this adapter; access not verified. Manual ID allowed.')
    if k not in DISCOVERY:return fallback
    headers={'Accept':'application/json'}
    if auth=='header':headers[cfg['auth_field']]=key
    elif auth=='bearer':headers['Authorization']='Bearer '+key
    try:
        raw,_=read(u.Request(DISCOVERY[k],headers=headers),20);obj=json.loads(raw)
        rows=obj if isinstance(obj,list) else obj.get('data',obj.get('models',[]))
        models=[]
        for x in rows:
            if isinstance(x,str):x={'id':x}
            mid=x.get('id') or x.get('name') or x.get('model')
            if not isinstance(mid,str):continue
            mid=mid.removeprefix('models/'); low=mid.lower()
            if k=='openai':ok=low.startswith(('gpt-image','dall-e','chatgpt-image'))
            elif k=='gemini':ok=('image' in low and 'generateContent' in x.get('supportedGenerationMethods',[]))
            elif k in ('together','deepinfra'):ok=str(x.get('type','')).lower() in ('image','text-to-image','image-generation') or any(t in low for t in ('flux','stable-diffusion','qwen-image','sdxl','z-image'))
            else:ok=True
            if ok:models.append(dict(id=mid,name=x.get('displayName') or mid,access='unknown',pricing=x.get('pricing')))
        result=dict(models=sorted({m['id']:m for m in models}.values(),key=lambda m:m['id']),source='live',message='Catalogue retrieved; generation entitlement and free credits are not verified.' + (' More pages may exist.' if isinstance(obj,dict) and obj.get('nextPageToken') else ''))
        _model_cache[ck]=(time.monotonic(),result);return result
    except urllib.error.HTTPError as e:
        return dict(models=[],source='error',message=f'Model discovery HTTP {e.code}. '+('Check API key or permissions.' if e.code in (401,403) else 'Rate limited; retry later.' if e.code==429 else 'Check provider endpoint or use manual ID.'))
    except Exception:return dict(models=[],source='error',message='Model discovery failed. Check connection or use manual ID.')
