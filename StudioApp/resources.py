import json, re, subprocess, math, shutil, tempfile, os, hashlib
from pathlib import Path
from fastapi import HTTPException
from functools import lru_cache
from source_import import Source, scan

def fail(message): raise HTTPException(400,message)
def read_json(p):
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}
def key(f):
    m=re.fullmatch(r'(.+)\.(\d+)[.-](\d+)',f.stem)
    return (m[1].lower(),int(m[2]),int(m[3])) if m else None
@lru_cache(maxsize=4096)
def duration(path,size,mtime):
    try:
        d=float(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','format=duration','-of','default=nw=1:nk=1',path],timeout=15).decode().strip())
        return d if math.isfinite(d) and d>0 else None
    except Exception:return None
def seconds(f):return duration(str(f),f.stat().st_size,f.stat().st_mtime_ns)
def inventory(p,files):
    meta=read_json(p/'project.json'); voices={key(f):f for f in files(p,'Voiceovers') if key(f)}; rows=[]
    for f in files(p,'Images'):
        k=key(f)
        if not k:continue
        v=voices.get(k); rows.append(dict(scene=k[1],index=k[2],image=f.name,voice=v.name if v else None,duration=seconds(v) if v else None))
    rows.sort(key=lambda x:(x['scene'],x['index']))
    music=[dict(name=f.name,duration=seconds(f)) for f in files(p,'BGM')]
    source=meta.get('source',''); title=Path(source).name if source else p.name
    return dict(title=title,source=source,rows=rows,music=music,total=sum(x['duration'] or 0 for x in rows),unknown=sum(x['duration'] is None for x in rows))
def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def refresh_plan(p):
    meta=read_json(p/'project.json'); old=read_json(p/'ResourceManifest.json')
    if not meta.get('source') or not old.get('pairs'):fail('No original import mapping; refresh unavailable for this project')
    s=Source(path=meta['source'],video_id=p.name,kind=meta['videoType'],recordings=[x['recording'] for x in old['pairs']],music=old['selected_music'])
    info,parsed,audio,music=scan(s)
    if info['errors']:fail('; '.join(info['errors']))
    if [(x['image'],x['recording'],x['target']) for x in info['pairs']]!=[(x['image'],x['recording'],x['target']) for x in old['pairs']]:fail('Source structure changed; refresh supports existing mappings only')
    changes=[]
    for (_,i,j,f),a,pair in zip(parsed,audio,info['pairs']):
        for kind,src,name in [('Images',f,pair['target']+f.suffix.lower()),('Voiceovers',a,pair['target']+a.suffix.lower()),('OriginalVoiceovers',a,a.name)]:
            dest=p/kind/name
            if not dest.exists() or digest(src)!=digest(dest):changes.append((src,dest))
    for f in music:
        dest=p/'BGM'/f.name
        if not dest.exists() or digest(f)!=digest(dest):changes.append((f,dest))
    token=hashlib.sha256(json.dumps([(str(a),str(b),digest(a),digest(b) if b.exists() else '') for a,b in changes]).encode()).hexdigest()
    return changes,token

def atomic_copy(src,dest):
    dest.parent.mkdir(exist_ok=True); fd,tmp=tempfile.mkstemp(dir=dest.parent,suffix='.tmp');os.close(fd)
    try:shutil.copy2(src,tmp);os.replace(tmp,dest)
    finally:Path(tmp).unlink(missing_ok=True)
