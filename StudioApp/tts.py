import hashlib, json, os, re, urllib.request, subprocess, tempfile, math
from pathlib import Path
from pydantic import BaseModel, Field
from typing import Literal
from fastapi import HTTPException
URL=os.getenv('KOKORO_URL','http://indian-history-tts:8880')
class Entry(BaseModel):
    scene:int=Field(ge=1,le=9999)
    image:int=Field(ge=1,le=3)
    text:str=Field(min_length=1,max_length=10000)
    voice:str|None=None
class Script(BaseModel):
    voice:str='am_onyx'
    speed:float=Field(1,ge=.75,le=1.25)
    entries:list[Entry]=Field(default_factory=list,max_length=10000)
class Request(BaseModel):
    script:Script
    mode:Literal['idle','immediate']='idle'
    scope:Literal['missing','selected','all','outdated']='missing'
    selected:list[str]=Field(default_factory=list)
    replace:bool=False

def voices():
    with urllib.request.urlopen(URL+'/v1/audio/voices',timeout=10) as r: return json.load(r)
def stem(pid,e):return f'{pid}.{e.scene:02}.{e.image:02}'
def validate_script(s,short):
    keys=[(e.scene,e.image) for e in s.entries]
    if len(keys)!=len(set(keys)) or any(short and e.image!=1 for e in s.entries):raise HTTPException(400,'Duplicate or invalid scene/image numbers')
    if any(not e.text.strip() for e in s.entries):raise HTTPException(400,'Empty narration')
def existing_audio(p,e):
    return [f for f in (p/'Voiceovers').glob('*') if f.is_file() and f.suffix.lower() in {'.m4a','.mp3','.wav','.aac','.flac'} and f.stem.lower()==stem(p.name,e).lower()]
def fingerprint(e,voice,speed):
    return hashlib.sha256(json.dumps([e.text,e.voice or voice,speed],ensure_ascii=False).encode()).hexdigest()
def metadata(p):
    f=p/'NarrationGenerated.json'
    return json.loads(f.read_text(encoding='utf8')) if f.exists() else {}
def audio_status(p,e,voice,speed):
    old=existing_audio(p,e)
    if not old:return 'missing'
    record=metadata(p).get(stem(p.name,e),{})
    return 'ready' if len(old)==1 and record.get('key')==fingerprint(e,voice,speed) and record.get('sha')==hashlib.sha256(old[0].read_bytes()).hexdigest() else 'outdated'
def generate(p,e,voice,speed,replace,cancel):
    dest=p/'Voiceovers';dest.mkdir(exist_ok=True)
    old=existing_audio(p,e); target=dest/(stem(p.name,e)+'.m4a')
    if old and not replace:raise RuntimeError('Audio already exists: '+target.name)
    if any(f!=target for f in old):raise RuntimeError('Remove or archive alternate-format audio manually: '+target.name)
    with tempfile.TemporaryDirectory(dir=p) as d:
        wav=Path(d)/'speech.wav'; out=Path(d)/'speech.m4a'
        req=urllib.request.Request(URL+'/v1/audio/speech',data=json.dumps(dict(model='kokoro',input=e.text,voice=e.voice or voice,speed=speed,response_format='wav')).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=600) as r, wav.open('wb') as f:
            while True:
                if cancel():raise RuntimeError('Cancelled')
                chunk=r.read(65536)
                if not chunk:break
                f.write(chunk)
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(wav),'-c:a','aac','-b:a','96k','-ar','24000','-ac','1',str(out)],check=True,timeout=120)
        m=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(out)],timeout=30))
        duration=float(m['format']['duration'])
        if not math.isfinite(duration) or duration<=0 or not any(x['codec_type']=='audio' for x in m['streams']):raise RuntimeError('Invalid audio')
        if cancel():raise RuntimeError('Cancelled')
        if existing_audio(p,e) and not replace:raise RuntimeError('Audio appeared during generation')
        digest=hashlib.sha256(out.read_bytes()).hexdigest()
        out.replace(target)
        records=metadata(p);records[stem(p.name,e)]={'key':fingerprint(e,voice,speed),'sha':digest,'voice':e.voice or voice,'speed':speed}
        tmp=p/'NarrationGenerated.tmp';tmp.write_text(json.dumps(records,indent=2),encoding='utf8');tmp.replace(p/'NarrationGenerated.json')
        return duration


def preview_audio(text,voice,speed):
    req=urllib.request.Request(URL+'/v1/audio/speech',data=json.dumps(dict(model='kokoro',input=text,voice=voice,speed=speed,response_format='wav')).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=180) as r:
        data=r.read(16*1024*1024+1)
    if len(data)>16*1024*1024 or len(data)<44 or data[:4]!=b'RIFF' or data[8:12]!=b'WAVE':raise ValueError('Invalid or oversized WAV response')
    return data
