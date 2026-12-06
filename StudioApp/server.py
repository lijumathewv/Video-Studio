import time, os, sys, re, sqlite3, json, threading, subprocess, shutil, uuid, math
from pathlib import Path
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal
ROOT=Path(__file__).resolve().parent.parent
from storage import ROOT as PROJECTS, all_projects, locate, ensure_channel
PROJECTS.mkdir(parents=True,exist_ok=True)
from queue_store import DB, Jobs, put, claim, connect
DB.parent.mkdir(parents=True,exist_ok=True)
app=FastAPI(title='Video Studio')
import channels
lock=threading.Lock(); preview_lock=threading.Lock(); jobs=Jobs()
EXT={'Images':{'.png','.jpg','.jpeg','.webp'},'Voiceovers':{'.m4a','.wav','.mp3','.aac','.flac'},'OriginalVoiceovers':{'.m4a','.wav','.mp3','.aac','.flac'},'BGM':{'.m4a','.wav','.mp3','.aac','.flac'}}
class Settings(BaseModel):
    backend:Literal["windows","linux"]="windows"
    mode:Literal["idle","immediate"]="immediate"
    engagement:bool=True
    cursor:bool=True
    clicks:bool=True
    open_fade:bool=True
    close_fade:bool=True
    endcard:bool=True
    endcard_type:Literal["video","image","auto"]="video"
    endcard_transition:Literal["dissolve","black","cut"]="dissolve"
    endcard_overlap:float=Field(1.2,ge=0,le=3)
    endcard_audio:Literal["original","mute","bgm","both"]="original"
    next_id:str=""
    next_title:str=Field("",max_length=180)
    custom_card:bool=False
    end_long:int=Field(15,ge=3,le=20)
    end_short:int=Field(5,ge=3,le=20)
    eng_duration:int=Field(7,ge=3,le=10)
    overlay_y:float=Field(.72,ge=.15,le=.85)
    intensity:Literal['subtle','cinematic','dynamic']='dynamic'
    transition:float=Field(.9,ge=0,le=2)
    bgm:float=Field(.35,ge=0,le=1)
    short:bool=False
    cpu:bool=False
    preview:bool=False
    limit:int=Field(3,ge=0,le=10000)
def project(pid):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',pid): raise HTTPException(400,'Invalid project ID')
    try:return locate(pid)
    except ValueError as e:raise HTTPException(404,str(e))
def existing(pid):
    p=project(pid)
    if not p.is_dir(): raise HTTPException(404,'Project not found')
    return p
def files(p,kind): return sorted(f for f in (p/kind).glob('*') if f.is_file() and f.suffix.lower() in EXT[kind])
def inspect(p):
    errors=[]; groups={}
    for kind in ('Images','Voiceovers'):
        d={}
        for f in files(p,kind):
            m=re.fullmatch(r'(.+)\.(\d+)[.-](\d+)',f.stem)
            if not m: errors.append('Invalid filename: '+f.name); continue
            k=(m[1].lower(),int(m[2]),int(m[3]))
            if k in d: errors.append('Duplicate: '+f.name)
            d[k]=f.name
        groups[kind]=d
    i,v=groups.values()
    if not i: errors.append('No images')
    if len({k[0] for k in i})>1: errors.append('Mixed video IDs')
    errors += ['Missing voiceover: '+i[k] for k in sorted(i.keys()-v.keys())]+['Missing image: '+v[k] for k in sorted(v.keys()-i.keys())]
    return {'id':p.name,'channel':p.parent.parent.name,'counts':{k:len(files(p,k)) for k in EXT},'errors':errors,'images':[i[k] for k in sorted(i)],'outputs':sorted(f.name for f in (p/'Output').glob('*.mp4') if re.fullmatch(re.escape(p.name)+r'-v\d+\.\d+\.\d+\.mp4',f.name)), 'samples':sorted(f.name for f in (p/'Preview').glob('*.mp4'))}
def db():
    c=connect(); c.execute('CREATE TABLE IF NOT EXISTS settings (id TEXT PRIMARY KEY, data TEXT)'); return c
@app.get('/api/projects')
def projects(): return [inspect(p) for p in all_projects()]
@app.post('/api/projects/{pid}')
def create(pid:str,channel:str=channels.DEFAULT):
    channels.require(channel)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',pid):raise HTTPException(400,'Invalid project ID')
    if any(p.name.casefold()==pid.casefold() for p in all_projects()):raise HTTPException(409,'Project ID already exists across channels')
    p=ensure_channel(channel,next(x['name'] for x in channels.listing() if x['id']==channel))/pid
    p.mkdir();channels.assign(pid,channel)
    for k in [*EXT,'Output','Cache']: (p/k).mkdir(exist_ok=True)
    return inspect(p)
@app.get('/api/projects/{pid}')
def detail(pid:str): return inspect(existing(pid))
@app.get('/api/settings/{pid}')
def get_settings(pid:str):
    existing(pid)
    with db() as c: row=c.execute('SELECT data FROM settings WHERE id=?',(pid,)).fetchone()
    return Settings(**json.loads(row[0])).model_dump() if row else Settings(short=pid.startswith(('IBS-','IH-S-'))).model_dump()
@app.put('/api/settings/{pid}')
def save(pid:str,s:Settings):
    existing(pid)
    with db() as c: c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(pid,s.model_dump_json()))
    return s
class Policy(BaseModel):
    mode:Literal['idle','immediate']
@app.put('/api/settings/{pid}/policy')
def save_policy(pid:str,r:Policy):
    with lock:
        settings=Settings(**get_settings(pid));settings.mode=r.mode;return save(pid,settings)
@app.post('/api/import/{pid}/{kind}')
def upload(pid:str,kind:str,items:list[UploadFile]=File(...)):
    p=existing(pid)
    if kind not in EXT: raise HTTPException(400,'Invalid resource type')
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()): raise HTTPException(409,'Render running')
        names=[x.filename or '' for x in items]; dest=p/kind; dest.mkdir(exist_ok=True)
        if len(set(n.lower() for n in names))!=len(names) or any(not n or '/' in n or '\\' in n or ':' in n or Path(n).suffix.lower() not in EXT[kind] or (dest/n).exists() for n in names): raise HTTPException(400,'Invalid or existing filename; no files overwritten')
        for x,n in zip(items,names):
            with (dest/n).open('xb') as f: shutil.copyfileobj(x.file,f)
    return inspect(p)
@app.post('/api/map/{pid}')
def mapping(pid:str,confirm:bool=False):
    p=existing(pid); images=files(p,'Images'); audio=files(p,'OriginalVoiceovers')
    def key(f):
        m=re.fullmatch(r'(.+)\.(\d+)[.-](\d+)',f.stem)
        if not m: raise HTTPException(400,'Invalid image: '+f.name)
        return (m[1].lower(),int(m[2]),int(m[3]))
    images.sort(key=key)
    if not images or len(images)!=len(audio) or any(not re.fullmatch(r'REC_\d{8}_\d{6}',f.stem) for f in audio): raise HTTPException(400,'Need equal counts and REC_YYYYMMDD_HHMMSS recordings')
    pairs=[{'image':i.name,'recording':a.name,'target':i.stem+a.suffix.lower()} for i,a in zip(images,audio)]
    if confirm:
        with lock:
            if any(j['status'] in ('running','queued') for j in jobs.values()): raise HTTPException(409,'Render running')
            dest=p/'Voiceovers'; dest.mkdir(exist_ok=True)
            if files(p,'Voiceovers') or len({x['target'].lower() for x in pairs})!=len(pairs): raise HTTPException(409,'Voiceovers must be empty and targets unique')
            for a,x in zip(audio,pairs): shutil.copy2(a,dest/x['target'])
    return pairs
@app.get('/api/media/{pid}/{kind}/{name}')
def media(pid:str,kind:str,name:str):
    p=existing(pid)
    if kind not in (*EXT,'Output','Preview','EndCard') or Path(name).name!=name or '\\' in name: raise HTTPException(400,'Invalid media')
    f=p/kind/name
    if not f.is_file() or f.resolve().parent!=(p/kind).resolve() or f.suffix.lower() not in (EXT[kind] if kind in EXT else {'.mp4'}): raise HTTPException(404,'Media not found')
    return FileResponse(f)
@app.post('/api/render/{pid}')
def render(pid:str,s:Settings):
    with lock:
        p=existing(pid); info=inspect(p)
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Narration generation pending')
        if info['errors']: raise HTTPException(400,'; '.join(info['errors']))
        if s.endcard:
            missing = (s.endcard_type=='video' and not (p/'EndCard/endcard.mp4').is_file()) or (s.endcard_type=='image' and not (p/'EndCard/custom.png').is_file()) or (s.endcard_type=='auto' and not s.next_title.strip())
            if missing:
                if s.limit: s.endcard=False
                else: raise HTTPException(400,'Configure EndCard or disable it before full rendering')
            s.custom_card=s.endcard_type=='image'
        engine=ROOT/'render_v21.py'
        if not engine.exists(): raise HTTPException(400,'render_v21.py missing in studio root')
        jid=uuid.uuid4().hex
        j={'id':jid,'project':pid,'status':'queued','lines':[],'current':0,'total':min(s.limit or len(info['images']),len(info['images'])),'settings':s.model_dump(),'created':time.time()}
        put(j); return j
@app.get('/api/jobs')
def all_jobs():
    with lock: return list(jobs.values())
@app.get('/api/jobs/{jid}')
def job(jid:str):
    with lock:
        if jid not in jobs: raise HTTPException(404,'Job not found')
        return jobs[jid]
from source_import import Source, scan, import_source
@app.post('/api/source/browse')
def browse():
    if os.name!='nt': raise HTTPException(400,'Native picker requires Windows; enter path manually')
    script="Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.FolderBrowserDialog; if($d.ShowDialog() -eq 'OK'){[Console]::WriteLine($d.SelectedPath)}"
    result=subprocess.run(['powershell.exe','-NoProfile','-STA','-Command',script],capture_output=True,text=True,timeout=300)
    if result.returncode: raise HTTPException(400,'Folder picker failed; enter path manually')
    return {'path':result.stdout.strip()}
@app.post('/api/source/scan')
def source_scan(s:Source): return scan(s)[0]
@app.post('/api/source/import')
def source_commit(s:Source,channel:str=channels.DEFAULT):
    channels.require(channel)
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()):raise HTTPException(409,'Render running')
        preview=scan(s)[0]
        if any(p.name.casefold()==preview['video_id'].casefold() for p in all_projects()):raise HTTPException(409,'Project ID already exists across channels')
        info=import_source(s,ensure_channel(channel,next(x['name'] for x in channels.listing() if x['id']==channel)))
        save(info['video_id'],Settings(short=info['kind']=='short',limit=1 if info['kind']=='short' else 3))
        channels.assign(info['video_id'],channel)
    return info
from resources import inventory, refresh_plan, atomic_copy, seconds
@app.get('/api/resources/{pid}')
def resource_list(pid:str):return inventory(existing(pid),files)
@app.post('/api/replace/{pid}/{kind}/{name}')
def replace_resource(pid:str,kind:str,name:str,item:UploadFile=File(...)):
    p=existing(pid)
    if kind not in ('Images','Voiceovers','BGM') or Path(name).name!=name or '\\' in name:raise HTTPException(400,'Invalid resource')
    dest=p/kind/name
    if dest not in files(p,kind) or Path(item.filename or '').suffix.lower()!=dest.suffix.lower():raise HTTPException(400,'Replacement must use the same file extension')
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()):raise HTTPException(409,'Render running')
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/name
            with src.open('wb') as f:shutil.copyfileobj(item.file,f)
            if not src.stat().st_size or (kind!='Images' and seconds(src) is None):raise HTTPException(400,'Invalid replacement')
            if kind=='Images':
                import cv2,numpy as np
                if cv2.imdecode(np.fromfile(str(src),dtype=np.uint8),cv2.IMREAD_COLOR) is None:raise HTTPException(400,'Invalid image')
            atomic_copy(src,dest)
    return {'ok':True}
@app.get('/api/refresh/{pid}')
def refresh_preview(pid:str):
    changes,token=refresh_plan(existing(pid));return {'changes':[str(b.relative_to(existing(pid))) for a,b in changes],'token':token}
class RefreshRequest(BaseModel):
    token:str
@app.post('/api/refresh/{pid}')
def refresh_commit(pid:str,s:RefreshRequest):
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()):raise HTTPException(409,'Render running')
        changes,token=refresh_plan(existing(pid))
        if token!=s.token:raise HTTPException(409,'Resources changed; preview again')
        for a,b in changes:
            if b.parent.name!='Images' and seconds(a) is None:raise HTTPException(400,'Invalid audio: '+a.name)
        for a,b in changes:atomic_copy(a,b)
    return {'updated':len(changes)}
@app.post('/api/endcard/{pid}')
def upload_card(pid:str,item:UploadFile=File(...)):
    from PIL import Image
    p=existing(pid)
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()): raise HTTPException(409,'Render running')
        if Path(item.filename or '').suffix.lower()=='.mp4':
            from finish import probe
            dest=p/'EndCard'; dest.mkdir(exist_ok=True)
            tmp=dest/('upload-'+uuid.uuid4().hex+'.mp4')
            try:
                with tmp.open('wb') as f: shutil.copyfileobj(item.file,f)
                meta=probe(tmp)
                if not any(x['codec_type']=='video' for x in meta['streams']) or float(meta['format']['duration'])<=0: raise ValueError('Invalid video')
                tmp.replace(dest/'endcard.mp4')
            except Exception: raise HTTPException(400,'Invalid MP4 video')
            finally: tmp.unlink(missing_ok=True)
            return {'ok':True,'duration':float(meta['format']['duration'])}
        try:
            im=Image.open(item.file).convert('RGB'); dest=p/'EndCard'; dest.mkdir(exist_ok=True); im.save(dest/'custom.png')
        except Exception: raise HTTPException(400,'Invalid image')
    return {'ok':True}
@app.post('/api/export/{pid}/{name}')
def export_video(pid:str,name:str):
    p=existing(pid); f=p/'Output'/name
    if Path(name).name!=name or not f.is_file() or f.suffix.lower()!='.mp4': raise HTTPException(400,'Invalid output')
    manifest=p/'ResourceManifest.json'
    if not manifest.exists(): raise HTTPException(400,'No original source manifest')
    data=json.loads(manifest.read_text(encoding='utf-8')); source=data.get('source') or data.get('source_folder') or data.get('path')
    if not isinstance(source,str): raise HTTPException(400,'Source path unavailable')
    dest=Path(source)/'10_EXPORT'; dest.mkdir(exist_ok=True); target=dest/name
    if target.exists(): raise HTTPException(409,'Export already exists')
    shutil.copy2(f,target); return {'path':str(target)}
@app.post('/api/host')
def host_update(data:dict):
    data['seen']=time.time()
    with connect() as c:c.execute('INSERT OR REPLACE INTO host VALUES (1,?)',(json.dumps(data),))
    return {'ok':True}
@app.get('/api/host')
def host_status():
    with connect() as c:r=c.execute('SELECT data FROM host WHERE id=1').fetchone()
    try:h=json.loads(r[0]) if r else {}
    except (TypeError,ValueError):h={}
    if not isinstance(h,dict):h={}
    seen=h.get('seen')
    age=None
    if isinstance(seen,(int,float)) and not isinstance(seen,bool) and math.isfinite(seen) and seen>0:
        elapsed=time.time()-seen
        if elapsed>=-300:age=max(0,elapsed)
    if age is None:h.pop('seen',None)
    h['heartbeat_age_seconds']=round(age,1) if age is not None else None
    h['online']=bool(age is not None and age<30)
    h['ready']=bool(h.get('ready')) if h['online'] else False
    h['worker_available']=bool(h['online'] and h.get('available',True) and not h.get('maintenance',False))
    h['availability']='maintenance' if h.get('maintenance') else 'offline' if not h['online'] else 'low_memory' if not h.get('available',True) else 'ready' if h.get('ready') else 'online_waiting'
    return h
@app.post('/api/worker/claim')
def worker_claim(data:dict):
    h=host_status(); ready=bool(h.get('ready') and h.get('online'))
    available=bool(h.get('worker_available',True)) if data['backend']=='windows' else True
    with lock:
        if preview_lock.locked():return None
        return claim(data['backend'],ready,available)
@app.post('/api/worker/update/{jid}')
def worker_update(jid:str,data:dict):
    with lock:
        j=jobs[jid]
        if j['status']!='running':return j
        cancel=j.get('cancel',False);j.update(data);j['cancel']=cancel;j['heartbeat']=time.time();put(j);return j
@app.post('/api/jobs/{jid}/cancel')
def cancel_job(jid:str):
    with lock:
        j=jobs[jid]
        if j['status']=='queued':j.update(status='cancelled',finished=time.time())
        elif j['status']=='running':j['cancel']=True
        put(j);return j
@app.post('/api/jobs/{jid}/interrupt')
def interrupt_job(jid:str):
    with lock:
        j=jobs[jid]
        heartbeat=j.get('heartbeat')
        heartbeat_valid=isinstance(heartbeat,(int,float)) and not isinstance(heartbeat,bool) and math.isfinite(heartbeat)
        if j['status']=='running' and (not heartbeat_valid or time.time()-heartbeat>120):
            j.update(status='failed',stage='failed',finished=time.time(),lines=(j.get('lines',[])+['Worker heartbeat timed out'])[-500:]);put(j)
        return j
from tts import Script, Request as TTSRequest, voices, validate_script, stem, existing_audio, audio_status
@app.get('/api/health/tts')
def health_tts():
    try:voices();return {'online':True}
    except Exception:return {'online':False}
def require_tts():
    if not health_tts()['online']:raise HTTPException(503,'Kokoro unavailable. Start indian-history-tts and check Docker networking.')
@app.get('/api/tts/voices')
def tts_voices():
    try:return voices()
    except Exception as e:raise HTTPException(503,'Kokoro unavailable: '+str(e))
class VoicePreview(BaseModel):
    text:str=Field(min_length=1,max_length=500)
    voice:str=Field(min_length=1,max_length=100)
    speed:float=Field(1,ge=.75,le=1.25)
@app.post('/api/tts/{pid}/preview')
def tts_preview(pid:str,r:VoicePreview):
    existing(pid)
    if not r.text.strip():raise HTTPException(400,'Enter preview text')
    from tts import preview_audio
    with lock:
        if any(j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Finish or cancel queued and running jobs before previewing')
        if not preview_lock.acquire(blocking=False):raise HTTPException(409,'Another preview is running')
    try:
        try:audio=preview_audio(r.text,r.voice,r.speed)
        except Exception as e:raise HTTPException(502,'Kokoro preview failed: '+str(e))
        return Response(audio,media_type='audio/wav',headers={'Cache-Control':'no-store'})
    finally:preview_lock.release()
@app.get('/api/tts/{pid}')
def tts_script(pid:str):
    p=existing(pid); f=p/'Narration.json'
    return json.loads(f.read_text(encoding='utf8')) if f.exists() else Script().model_dump()
@app.put('/api/tts/{pid}')
def tts_save(pid:str,s:Script):
    p=existing(pid);validate_script(s,get_settings(pid)['short'])
    with lock:
        if any(j['status'] in ('queued','running') and j['project']==pid for j in jobs.values()):raise HTTPException(409,'Project has active jobs')
        f=p/'Narration.json';tmp=p/'Narration.tmp';tmp.write_text(s.model_dump_json(indent=2),encoding='utf8');tmp.replace(f)
    return s
@app.post('/api/tts/{pid}/generate')
def tts_enqueue(pid:str,r:TTSRequest):
    p=existing(pid);validate_script(r.script,get_settings(pid)['short']);require_tts()
    with lock:
        if any(j['status'] in ('queued','running') and j['project']==pid for j in jobs.values()):raise HTTPException(409,'Project has active jobs')
        entries=[e for e in r.script.entries if (r.scope!='selected' or stem(pid,e) in r.selected) and (r.scope!='missing' or not existing_audio(p,e)) and (r.scope!='outdated' or audio_status(p,e,r.script.voice,r.script.speed)=='outdated')]
        if not entries:raise HTTPException(400,'No narration selected or missing')
        if not r.replace and any(existing_audio(p,e) for e in entries):raise HTTPException(409,'Existing audio: explicitly enable replacement')
        f=p/'Narration.json';tmp=p/'Narration.tmp';tmp.write_text(r.script.model_dump_json(indent=2),encoding='utf8');tmp.replace(f)
        j=dict(id=uuid.uuid4().hex,project=pid,kind='tts',status='queued',lines=[],current=0,total=len(entries),created=time.time(),settings=dict(backend='linux',mode=r.mode,voice=r.script.voice,speed=r.script.speed,replace=r.replace,entries=[e.model_dump() for e in entries]));put(j);return j
@app.post('/api/tts/{pid}/status')
def narration_status(pid:str,s:Script):
    p=existing(pid);return {stem(pid,e):audio_status(p,e,s.voice,s.speed) for e in s.entries}
@app.get('/api/source/folders')
def source_folders(path:str=''):
    root=Path('/sources') if os.name!='nt' else Path(os.getenv('STUDIO_SOURCE_ROOT','D:/Youtube'))
    from source_import import source_path
    p=Path(source_path(path)).resolve() if path else root.resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_dir():raise HTTPException(400,'Select a folder under D:/Youtube')
    return {'path':str(p),'parent':str(p.parent) if p!=root.resolve() else None,'folders':[{'name':f.name,'path':str(f)} for f in sorted(p.iterdir()) if f.is_dir() and f.resolve().is_relative_to(root.resolve())]}
@app.post('/api/tts/{pid}/export')
def export_narration(pid:str):
    p=existing(pid);f=p/'ResourceManifest.json'
    if not f.exists():raise HTTPException(400,'No original production folder linked')
    source=Path(json.loads(f.read_text(encoding='utf8'))['path']);root=Path('/sources') if os.name!='nt' else Path(os.getenv('STUDIO_SOURCE_ROOT','D:/Youtube'))
    if not source.is_dir() or not source.resolve().is_relative_to(root.resolve()):raise HTTPException(400,'Source unavailable')
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        dest=source/'03_VOICEOVER';dest.mkdir(exist_ok=True);copied=[];skipped=[]
        for a in files(p,'Voiceovers'):
            t=dest/a.name
            if t.exists():skipped.append(a.name);continue
            atomic_copy(a,t);copied.append(a.name)
        return {'copied':copied,'skipped':skipped}
from imagegen import Production, Generate, load as load_production, key as image_key, existing as existing_image, status as image_status, atomic_json, records as image_records, fingerprint as image_fingerprint
from providers import Profile, load as provider_load, save as provider_save, public as provider_public, history as provider_history
@app.get('/api/provider/{pid}')
def provider_get(pid:str):
    existing(pid);return {'profile':provider_public(provider_load(pid)), 'usage':provider_history(pid)}
@app.put('/api/provider/{pid}')
def provider_put(pid:str,p:Profile):
    existing(pid)
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        try:provider_save(pid,p)
        except ValueError as e:raise HTTPException(400,str(e))
    return provider_get(pid)
@app.get('/api/images/{pid}')
def image_script(pid:str):
    p=existing(pid); d=load_production(p)
    return {'script':d.model_dump() if d else None,'configured':bool(provider_load(pid) and provider_load(pid).authorized),'status':{image_key(p,e):image_status(p,e,d.aspectRatio,d.visualMethod,d.sourcePriorities,d.fallbackMethods,d.visualTemplate) for e in d.entries} if d else {},'files':[f.name for f in files(p,'Images')],'records':image_records(p)}
@app.put('/api/images/{pid}')
def image_save(pid:str,d:Production,import_narration:bool=False):
    p=existing(pid)
    if d.videoId!=pid:raise HTTPException(400,'Video ID mismatch')
    from visual_templates import default_template,merge
    try:merge(default_template(),d.visualTemplate)
    except ValueError as exc:raise HTTPException(400,str(exc))
    short=d.videoType=='short'; keys={(e.scene,e.image) for e in d.entries}
    if not keys or len(keys)!=len(d.entries) or d.aspectRatio!=('9:16' if short else '16:9') or any({i for n,i in keys if n==scene}!=set(range(1,2 if short else 4)) for scene in range(1,max(n for n,i in keys)+1)):raise HTTPException(400,'Invalid scene grouping or aspect ratio')
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        atomic_json(p/'Production.json',d.model_dump())
        settings=Settings(**get_settings(pid));settings.short=short;save(pid,settings)
        if import_narration and all(e.text.strip() for e in d.entries):
            narration=Script(voice=d.voice,speed=d.speed,entries=[e.model_dump() for e in d.entries]);atomic_json(p/'Narration.json',narration.model_dump())
    return image_script(pid)
@app.post('/api/images/{pid}/non-ai/preview')
def image_non_ai_preview(pid:str,d:dict):
    p=existing(pid);production=load_production(p)
    if not production:raise HTTPException(400,'Save Production JSON before importing visual settings')
    from non_ai_import import NonAIImport,merge_visuals
    try:
        patch=NonAIImport(**d);merged,preview=merge_visuals(production,patch)
        preview['result']=merged.model_dump()
        return preview
    except (ValueError,TypeError) as exc:raise HTTPException(400,str(exc))
@app.post('/api/images/{pid}/non-ai/apply')
def image_non_ai_apply(pid:str,d:dict):
    p=existing(pid);production=load_production(p)
    if not production:raise HTTPException(400,'Save Production JSON before importing visual settings')
    from non_ai_import import NonAIImport,merge_visuals
    try:merged,preview=merge_visuals(production,NonAIImport(**d))
    except (ValueError,TypeError) as exc:raise HTTPException(400,str(exc))
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        atomic_json(p/'Production.json',merged.model_dump())
    return {'preview':preview,**image_script(pid)}
@app.post('/api/images/{pid}/generate')
def image_enqueue(pid:str,r:Generate):
    p=existing(pid);d=load_production(p)
    if not d or not r.confirmed:raise HTTPException(400,'Save script and confirm generation')
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        entries=[e for e in d.entries if (r.scope!='selected' or image_key(p,e) in r.selected) and (r.scope!='missing' or not existing_image(p,e))]
        if r.visualTab:
            entries=[e for e in entries if ((e.visualMethod if e.visualMethod!='inherit' else d.visualMethod)=='cloud')==(r.visualTab=='ai')]
        if not entries:raise HTTPException(400,'No matching images')
        from providers import check_budget
        try:
            cloud=[e for e in entries if (e.visualMethod if e.visualMethod!='inherit' else d.visualMethod)=='cloud']
            if cloud:check_budget(pid,cloud)
        except RuntimeError as e:raise HTTPException(400,str(e))
        metrics=dict(requested=len(entries),successful=0,failed=0,historical_retrieval=0,local_generation=0,fallback_count=0)
        j=dict(id=uuid.uuid4().hex,project=pid,kind='imagegen',status='queued',lines=[],current=0,total=len(entries),created=time.time(),metrics=metrics,results=[],settings=dict(backend='linux',mode=r.mode,ratio=d.aspectRatio,visualMethod=d.visualMethod,sourcePriorities=d.sourcePriorities,fallbackMethods=d.fallbackMethods,visualTemplate=d.visualTemplate,period=d.period,visualTab=r.visualTab,refreshSearch=r.refreshSearch,entries=[e.model_dump() for e in entries]));put(j);return j
@app.post('/api/images/{pid}/approve/{name}')
def approve_image(pid:str,name:str):
    p=existing(pid);d=load_production(p)
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        e=next((e for e in d.entries if image_key(p,e)==name),None) if d else None
        if not e:raise HTTPException(404,'Entry missing')
        old=existing_image(p,e)
        if len(old)!=1:raise HTTPException(400,'Expected exactly one image')
        import hashlib
        from historical_library import remember, normalized, export_attribution
        prior=image_records(p).get(name,{})
        meta=prior.get('provenance',{})
        if meta.get('id') and meta.get('original_digest'):
            original=p/'OriginalImages'/(name+'.png')
            if not original.is_file() or prior.get('sha')!=hashlib.sha256(old[0].read_bytes()).hexdigest():raise HTTPException(409,'Image changed; regenerate before approving provenance')
            try:remember(normalized(original.read_bytes()),meta)
            except ValueError as exc:raise HTTPException(400,str(exc))
        for component in meta.get('components',[]):
            digest=component.get('original_digest','');cached=p/'Cache'/'CollageComponents'/(digest+'.png')
            if digest and cached.is_file():
                try:remember(normalized(cached.read_bytes()),component)
                except ValueError as exc:raise HTTPException(400,str(exc))
        r=image_records(p)
        if prior.get('sha')!=hashlib.sha256(old[0].read_bytes()).hexdigest():r.pop(name,None)
        r[name]={**r.get(name,{}),'key':image_fingerprint(e,d.aspectRatio,d.visualMethod,d.sourcePriorities,d.fallbackMethods,d.visualTemplate),'sha':hashlib.sha256(old[0].read_bytes()).hexdigest(),'approved':True};atomic_json(p/'ImageGenerated.json',r)
        export_attribution(p)
    return image_script(pid)


from providers import CAT, standard, credential, store_credential, migrate, all_usage, get_override, set_override
migrate()
@app.get('/api/ai/catalog')
def ai_catalog():return [{'id':k,'name':v['name'],'model':v['model'],'has_key':bool(credential(k)),'auth':v.get('auth','bearer')} for k,v in CAT.items()]
@app.put('/api/ai/credentials/{k}')
def ai_credentials(k:str,d:dict):
    if k not in CAT:raise HTTPException(400,'Unknown provider')
    if any(j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Wait for jobs to finish')
    store_credential(k,str(d.get('api_key','')));return {'saved':True}
@app.get('/api/ai/models/{k}')
def ai_models(k:str,refresh:bool=False):
    from providers import discover
    if k not in CAT:raise HTTPException(400,'Unknown provider')
    return discover(k,refresh)
@app.get('/api/ai/usage')
def ai_usage():return all_usage()
@app.put('/api/ai/select/{pid}')
def ai_select(pid:str,d:dict):
    existing(pid)
    try:
        p=standard(d['provider'],d.get('model',''),Profile(endpoint='https://example.invalid',authorized=bool(d.get('authorized',False)),estimate=d.get('estimate'),budget=d.get('budget',0)))
        if p.auth!='none' and not p.api_key:raise ValueError('Save API key first')
        return provider_put(pid,p)
    except (ValueError,KeyError) as e:raise HTTPException(400,str(e))
@app.get('/api/ai/override/{pid}/{key}')
def ai_override_get(pid:str,key:str):
    existing(pid);return get_override(pid,key)
@app.put('/api/ai/override/{pid}/{key}')
def ai_override_put(pid:str,key:str,d:dict):
    existing(pid)
    if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
    if d and (d.get('provider') not in CAT or not isinstance(d.get('estimate'),(int,float)) or d['estimate']<0):raise HTTPException(400,'Provider and nonnegative estimate required')
    set_override(pid,key,d);return {'saved':True}

@app.post('/api/jobs/{jid}/retry')
def retry_job(jid:str):
    import copy
    old=job(jid)
    if old['status'] not in ('failed','partial_failure','cancelled','interrupted'):raise HTTPException(409,'Job is not retryable')
    pid=old['project'];p=existing(pid);settings=copy.deepcopy(old['settings']);kind=old.get('kind')
    settings['mode']=get_settings(pid)['mode']
    if kind=='tts':
        from tts import Entry
        require_tts()
        entries=[Entry(**e) for e in settings['entries'][old.get('current',0):]]
        entries=[e for e in entries if audio_status(p,e,settings['voice'],settings['speed'])!='ready']
        if not entries:raise HTTPException(400,'No unfinished narration')
        settings['entries']=[e.model_dump() for e in entries];total=len(entries)
    elif kind=='imagegen':
        from imagegen import Entry
        settings['refreshSearch']=True
        from providers import check_budget
        failed={row.get('key') for row in old.get('results',[]) if row.get('status')=='failed'}
        failed.update(line.split(' FAILED: ',1)[0] for line in old.get('lines',[]) if ' FAILED: ' in line)
        entries=[Entry(**e) for i,e in enumerate(settings['entries']) if i>=old.get('current',0) or image_key(p,Entry(**e)) in failed]
        if not entries:raise HTTPException(400,'No unfinished images')
        try:
            cloud=[e for e in entries if (e.visualMethod if e.visualMethod!='inherit' else settings.get('visualMethod','cloud'))=='cloud']
            if cloud:check_budget(pid,cloud)
        except RuntimeError as e:raise HTTPException(400,str(e))
        latest=load_production(p)
        if latest:
            current_entries={image_key(p,e):e for e in latest.entries}
            entries=[current_entries.get(image_key(p,e),e) for e in entries]
            if settings.get('visualTab')=='nonai' and any((e.visualMethod if e.visualMethod!='inherit' else settings.get('visualMethod','cloud'))=='cloud' for e in entries):raise HTTPException(400,'Non-AI retry cannot use cloud')
        settings['entries']=[e.model_dump() for e in entries];total=len(entries)
    else:return render(pid,Settings(**settings))
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        metrics=dict(requested=total,successful=0,failed=0,historical_retrieval=0,local_generation=0,fallback_count=0) if kind=='imagegen' else None
        j=dict(id=uuid.uuid4().hex,project=pid,kind=kind,status='queued',lines=[],current=0,total=total,created=time.time(),settings=settings)
        if metrics is not None:j.update(metrics=metrics,results=[])
        put(j);return j

@app.get('/api/channels')
def list_channels():return channels.listing()
@app.post('/api/channels')
def new_channel(d:dict):return channels.create(str(d.get('name','')))
@app.get('/api/visual-template/{pid}')
def visual_template_get(pid:str):
    existing(pid)
    from visual_templates import get_channel
    channel_id=channels.channel(pid)
    production=load_production(project(pid))
    return {'channel':channel_id,'template':get_channel(channel_id),'projectOverride':production.visualTemplate if production else {}}
@app.put('/api/visual-template/{pid}')
def visual_template_put(pid:str,d:dict):
    existing(pid)
    if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
    from visual_templates import save_channel
    try:return {'channel':channels.channel(pid),'template':save_channel(channels.channel(pid),d)}
    except ValueError as exc:raise HTTPException(400,str(exc))
@app.get('/api/historical/sources')
def historical_sources():
    from museum_search import status as met_status
    from smithsonian_search import status as smithsonian_status
    return [
        {'id':'library','name':'Approved historical image library','available':True,'configured':True,'message':'Local'},
        {'id':'commons','name':'Wikimedia Commons','available':True,'configured':True,'message':'Live availability checked during search'},
        met_status(),smithsonian_status(),
    ]
@app.put('/api/historical/smithsonian-key')
def historical_smithsonian_key(d:dict):
    if any(j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Wait for jobs to finish')
    value=str(d.get('api_key','')).strip()
    if value and (len(value)<8 or len(value)>500):raise HTTPException(400,'Invalid Smithsonian API key')
    store_credential('smithsonian',value)
    return {'saved':True,'configured':bool(value)}
@app.post('/api/historical/sources/{provider}/check')
def historical_source_check(provider:Literal['commons','met','smithsonian']):
    try:
        if provider=='commons':
            from commons_search import fetch_query
            fetch_query('history',True)
        elif provider=='met':
            from museum_search import search_met
            search_met('history',refresh=True,limit=1)
        else:
            from smithsonian_search import search_smithsonian
            search_smithsonian('history',refresh=True,limit=1)
        return {'available':True}
    except (RuntimeError,OSError,ValueError) as exc:return {'available':False,'message':str(exc)}
@app.post('/api/source/update/{pid}')
def source_update(pid:str,s:Source):
    import tempfile
    from resources import atomic_copy
    p=existing(pid)
    if s.video_id!=pid or s.kind!=('short' if get_settings(pid)['short'] else 'long'):raise HTTPException(400,'Target project or format mismatch')
    with lock:
        if any(j['status'] in ('running','queued') for j in jobs.values()):raise HTTPException(409,'Wait for jobs to finish')
        with tempfile.TemporaryDirectory(dir=PROJECTS) as tmp:
            info=import_source(s,Path(tmp));stage=Path(tmp)/pid
            if any(not x.name.upper().startswith(pid.upper()+'.') for x in Path(info['path']).joinpath('04_IMAGES').glob('*') if x.suffix.lower() in EXT['Images']):raise HTTPException(400,'Source image IDs do not match target project')
            pairs=[]
            for kind in EXT:
                if kind not in s.resources:continue
                for f in (stage/kind).iterdir():
                    dest=p/kind/f.name
                    if kind in ('Images','Voiceovers') and any(x.stem.lower()==f.stem.lower() and x.name!=f.name for x in files(p,kind)):raise HTTPException(409,'Archive alternate-format resource first: '+f.name)
                    if dest.exists() and not s.replace:raise HTTPException(409,'Replacement not approved: '+f.name)
                    pairs.append((f,dest))
            for f,dest in pairs:atomic_copy(f,dest)
            return info

@app.post('/api/historical/{pid}/search/{name}')
def historical_search(pid:str,name:str,refresh:bool=False):
    from historical_candidates import discover
    p=existing(pid);d=load_production(p)
    e=next((e for e in d.entries if image_key(p,e)==name),None) if d else None
    if not e:raise HTTPException(404,'Entry missing')
    if (e.visualMethod if e.visualMethod!='inherit' else d.visualMethod) not in ('commons','auto'):raise HTTPException(400,'Select automatic or historical-source visual method')
    try:return discover(p,e,d.period,refresh)
    except (ValueError,OSError,RuntimeError) as exc:raise HTTPException(502,str(exc))

@app.get('/api/historical/{pid}/attribution/{format}')
def historical_credits(pid:str,format:Literal['txt','json']):
    p=existing(pid)
    with lock:
        if any(j['project']==pid and j['status'] in ('queued','running') for j in jobs.values()):raise HTTPException(409,'Project busy')
        from historical_library import export_attribution
        export_attribution(p)
    return FileResponse(p/('Attribution.'+format),filename=pid+'-Attribution.'+format)

if (Path(__file__).parent/'frontend/dist').is_dir(): app.mount('/',StaticFiles(directory=Path(__file__).parent/'frontend/dist',html=True),name='ui')
