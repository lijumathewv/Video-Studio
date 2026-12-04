import hashlib,json,subprocess,math
from pathlib import Path
VERSION="0.6.8"
def destination(p,s):
    return p/'Preview'/f'{p.name}-sample.mp4' if s.limit or s.preview else p/'Output'/f'{p.name}-v{VERSION}.mp4'
def cache_key(p,s,backend,engine):
    h=hashlib.sha256()
    h.update(engine.read_bytes());h.update(json.dumps([backend,s.cpu,s.short,s.preview,s.limit,s.intensity,s.transition,s.bgm]).encode())
    for folder,ext in [('Images',{'.png','.jpg','.jpeg','.webp'}),('Voiceovers',{'.m4a','.wav','.mp3','.aac','.flac'}),('BGM',{'.m4a','.wav','.mp3','.aac','.flac'})]:
        for f in sorted((p/folder).glob('*')):
            if not f.is_file() or f.suffix.lower() not in ext:continue
            h.update(json.dumps([folder,f.name,f.stat().st_size]).encode())
            with f.open('rb') as r:
                for chunk in iter(lambda:r.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def validate(path):
    m=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    d=float(m['format']['duration']);types={x['codec_type'] for x in m['streams']}
    if not math.isfinite(d) or d<=0 or not {'video','audio'}<=types:raise ValueError('Invalid rendered video')
