import re, shutil, csv, json, tempfile, subprocess, math, hashlib, os
from pathlib import Path
from fastapi import HTTPException
from pydantic import BaseModel
class Source(BaseModel):
    path:str
    video_id:str=''
    kind:str='auto'
    recordings:list[str]|None=None
    music:list[str]|None=None
    token:str=''
    resources:list[str]=['Images','Voiceovers','OriginalVoiceovers','BGM']
    replace:bool=False

def fail(s): raise HTTPException(400,s)
def source_path(value):
    if os.name != 'nt':
        root=os.getenv('STUDIO_HOST_SOURCE_ROOT','D:/Youtube').replace('\\','/').rstrip('/')
        v=value.replace('\\','/')
        if v.casefold()==root.casefold():return '/sources'
        if v.casefold().startswith(root.casefold()+'/'):return '/sources/'+v[len(root)+1:]
    return value
def scan(s):
    p=Path(source_path(s.path)).expanduser()
    if not p.is_dir(): fail('Source folder not found')
    p=p.resolve()
    def get(folder,ext):
        d=p/folder
        if not d.is_dir(): return []
        return sorted((f for f in d.iterdir() if f.is_file() and f.suffix.lower() in ext),key=lambda f:f.name.lower())
    images=get('04_IMAGES',{'.png','.jpg','.jpeg','.webp'}); audio=get('03_VOICEOVER',{'.m4a','.wav','.mp3','.aac','.flac'}); music=get('07_SFX',{'.m4a','.wav','.mp3','.aac','.flac'})
    parsed=[]; errors=[]
    for f in images:
        m=re.fullmatch(r'(.+)\.(\d+)(?:[.-](\d+))?',f.stem)
        if not m: errors.append('Unrecognised image: '+f.name); continue
        parsed.append((m[1],int(m[2]),int(m[3] or 1),f))
    ids={x[0].upper() for x in parsed}; pid=s.video_id.strip().upper() or (next(iter(ids)) if len(ids)==1 else '')
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{0,79}',pid): errors.append('Enter a valid video ID')
    if len(ids)>1: errors.append('Mixed image video IDs')
    kind=s.kind if s.kind!='auto' else ('short' if pid.startswith(('IBS-','IH-S-')) or (parsed and all(x[2]==1 for x in parsed)) else 'long')
    if kind not in ('short','long'): fail('Invalid video type')
    parsed.sort(key=lambda x:(x[1],x[2])); keys=[(x[1],x[2]) for x in parsed]; n=max((x[1] for x in parsed),default=0)
    if n>10000: fail('Scene number too large')
    if keys and keys!=[(i,j) for i in range(1,n+1) for j in range(1,2 if kind=='short' else 4)]: errors.append('Missing, duplicate or invalid scene/image numbers')
    def choose(items,names):
        d={f.name:f for f in items}
        if names is None:return items
        if len(set(names))!=len(names) or any(x not in d for x in names):fail('Invalid resource selection')
        return [d[x] for x in names]
    selected=choose(audio,s.recordings); bgm=choose(music,s.music)
    if selected and len(selected)!=len(parsed): errors.append('Image and selected recording counts differ')
    if s.recordings is None and any(not re.fullmatch(r'REC_\d{8}_\d{6}',f.stem,re.I) for f in audio): errors.append('Non-timestamp recordings: explicitly confirm recording order')
    pairs=[{'image':f.name,'recording':a.name,'target':f'{pid}.{i:02}.{j:02}','scene':i} for (_,i,j,f),a in zip(parsed,selected)]
    signature=hashlib.sha256(json.dumps([str(p),pid,kind,[(str(f),f.stat().st_size,f.stat().st_mtime_ns) for f in images+audio+music],[f.name for f in selected],[f.name for f in bgm]]).encode()).hexdigest()
    return {'path':str(p),'video_id':pid,'kind':kind,'scenes':n,'images':len(images),'recordings':[f.name for f in audio],'selected':[f.name for f in selected],'music':[f.name for f in music],'selected_music':[f.name for f in bgm],'pairs':pairs,'errors':errors,'token':signature},parsed,selected,bgm

def import_source(s,projects):
    info,parsed,audio,music=scan(s)
    if info['errors']:fail('; '.join(info['errors']))
    if s.token!=info['token']:fail('Source or selection changed; scan again')
    dest=projects/info['video_id']
    if dest.exists():raise HTTPException(409,'Project already exists; existing resources preserved')
    for f in audio+music:
        try:
            d=float(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=duration','-of','default=nw=1:nk=1',str(f)],timeout=30).decode().strip())
            if not math.isfinite(d) or d<=0:raise ValueError()
        except Exception:fail('Cannot validate audio duration: '+f.name)
    stage=Path(tempfile.mkdtemp(prefix='.import-',dir=projects))
    try:
        for k in ['Images','OriginalVoiceovers','Voiceovers','BGM','Output','CacheV21','Logs']:(stage/k).mkdir()
        for _,i,j,f in parsed:
            shutil.copy2(f,stage/'Images'/(f"{info['video_id']}.{i:02}.{j:02}"+f.suffix.lower()))
        for a,pair in zip(audio,info['pairs']):
            shutil.copy2(a,stage/'OriginalVoiceovers'/a.name); shutil.copy2(a,stage/'Voiceovers'/(pair['target']+a.suffix.lower()))
        for f in music:shutil.copy2(f,stage/'BGM'/f.name)
        (stage/'ResourceManifest.json').write_text(json.dumps(info,indent=2),encoding='utf8')
        (stage/'project.json').write_text(json.dumps({'source':info['path'],'videoId':info['video_id'],'videoType':info['kind']},indent=2),encoding='utf8')
        with (stage/'VoiceoverMapping.csv').open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=['image','recording','target','scene']);w.writeheader();w.writerows(info['pairs'])
        if dest.exists():fail('Project already exists')
        stage.rename(dest)
    finally:
        if stage.exists():shutil.rmtree(stage)
    return info
