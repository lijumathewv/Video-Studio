import argparse, json, math, re, subprocess, sys, time, hashlib
from pathlib import Path
import cv2
import numpy as np
p=argparse.ArgumentParser(); p.add_argument('project',type=Path)
for flag in ('short','cpu','preview'): p.add_argument('--'+flag,action='store_true')
p.add_argument('--limit',type=int,default=0); p.add_argument('--bgm-volume',type=float,default=.35); p.add_argument('--intensity',choices=['subtle','cinematic','dynamic'],default='dynamic'); p.add_argument('--transition',type=float,default=.9)
p.add_argument('--work-dir',type=Path); a=p.parse_args(); root=a.project.resolve(); fps=30; w,h=(1080,1920) if a.short else (1920,1080)
if a.preview: w,h=w//2,h//2
if a.limit<0 or not 0<=a.bgm_volume<=1 or not 0<=a.transition<=2: p.error('Invalid settings')
cache=a.work_dir or root/'CacheV21'; out=cache if a.work_dir else root/'Output'; cache.mkdir(parents=True,exist_ok=True); out.mkdir(exist_ok=True); log=out/'render-v21.log'
cv2.setNumThreads(2)
def ff(*args):
    cmd=['ffmpeg','-hide_banner','-loglevel','warning','-nostdin','-y',*map(str,args)]
    with log.open('a',encoding='utf8') as f: subprocess.run(cmd,stdout=f,stderr=f,check=True)
def probe(path):
    return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)]))
def scan(folder,exts):
    result={}
    for f in folder.iterdir():
        if f.suffix.lower() not in exts: continue
        m=re.fullmatch(r'(.+)\.(\d+)[.-](\d+)',f.stem)
        if not m: raise ValueError('Invalid filename: '+f.name)
        k=(m[1].lower(),int(m[2]),int(m[3]))
        if k in result: raise ValueError('Duplicate: '+f.name)
        result[k]=f
    return result
# start/end zoom and horizontal/vertical offsets, relative to safe travel
PRESETS=[(0,1,0,0,0,0),(1,0,0,0,0,0),(.7,.7,-1,1,0,0),(.7,.7,1,-1,0,0),(.7,.7,0,0,1,-1),(.7,.7,0,0,-1,1),(0,1,-1,1,1,-1),(1,0,1,-1,-1,1),(.2,.9,-1,1,0,0),(.9,.2,0,0,1,-1),(.3,.6,-1,1,-1,1),(.4,.4,0,0,0,0)]
def camera(path,i):
    src=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_COLOR)
    if src is None: raise ValueError('Cannot decode '+str(path))
    sh,sw=src.shape[:2]; fit=min(w/sw,h/sh); cover=max(w/sw,h/sh)
    # Full bleed; restrained zoom protects text near the edges.
    strength={'subtle':.025,'cinematic':.05,'dynamic':.08}[a.intensity]
    z0,z1,x0,x1,y0,y1=PRESETS[i%len(PRESETS)]
    def frame(t):
        t=max(0,min(1,t)); t=t*t*(3-2*t)
        scale=cover*(1+strength*(z0+(z1-z0)*t))
        dx=(w-sw*scale)/2; dy=(h-sh*scale)/2
        tx=dx+abs(dx)*.65*(x0+(x1-x0)*t)
        ty=dy+abs(dy)*.65*(y0+(y1-y0)*t)
        mat=np.array([[scale,0,tx],[0,scale,ty]],dtype=np.float64)
        return cv2.warpAffine(src,mat,(w,h),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
    return frame

def main():
    images=scan(root/'Images',{'.png','.jpg','.jpeg','.webp'}); voices=scan(root/'Voiceovers',{'.m4a','.wav','.mp3','.aac','.flac'})
    if not images or images.keys()!=voices.keys() or len({k[0] for k in images})!=1: raise ValueError('Resource mismatch or mixed video IDs')
    keys=sorted(images); keys=keys[:a.limit] if a.limit else keys
    durations=[probe(voices[k]) for k in keys]
    if any(not math.isfinite(d) or d<=0 for d in durations): raise ValueError('Invalid duration')
    frames=[max(1,math.ceil(d*fps)) for d in durations]; total=sum(frames)/fps
    music=sorted(f for f in (root/'BGM').glob('*') if f.suffix.lower() in {'.mp3','.wav','.m4a','.flac','.aac'})
    start=time.monotonic(); video=cache/'video.mp4'
    def render(encoder):
        opts=['-global_quality','19'] if encoder=='h264_qsv' else ['-preset','veryfast','-crf','18','-threads','4']
        cmd=['ffmpeg','-hide_banner','-loglevel','warning','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-an','-pix_fmt','nv12' if encoder=='h264_qsv' else 'yuv420p','-c:v',encoder,*opts,'-g','60',str(video)]
        with log.open('a',encoding='utf8') as f:
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=f,stderr=f)
            try:
                current=camera(images[keys[0]],0)
                incoming=0
                for i,n in enumerate(frames):
                    print(f'[{i+1}/{len(keys)}] {images[keys[i]].name} | {n/fps:.2f}s | {encoder}',flush=True)
                    nxt=camera(images[keys[i+1]],i+1) if i+1<len(keys) else None
                    overlap=min(round(a.transition*fps),n//3,frames[i+1]//3) if nxt else 0
                    for j in range(n):
                        frame=current((j+incoming)/max(1,n-1+incoming))
                        if overlap and j>=n-overlap:
                            alpha=(j-(n-overlap)+1)/overlap; alpha=alpha*alpha*(3-2*alpha)
                            next_frame=nxt((j-(n-overlap))/max(1,frames[i+1]-1+overlap))
                            frame=cv2.addWeighted(frame,1-alpha,next_frame,alpha,0)
                        proc.stdin.write(frame.tobytes())
                    incoming=overlap
                    current=nxt
                proc.stdin.close()
                if proc.wait()!=0: raise RuntimeError('Video encoder failed')
            finally:
                if proc.poll() is None: proc.kill();proc.wait()
    try: render('libx264' if a.cpu else 'h264_qsv')
    except (BrokenPipeError,RuntimeError):
        if a.cpu: raise
        print('QSV failed; retrying CPU',flush=True);render('libx264')
    def concat(name,paths):
        f=cache/name; f.write_text(''.join("file '"+x.name+"'\n" for x in paths),encoding='utf8');return f
    wavs=[]
    for i,(k,n) in enumerate(zip(keys,frames)):
        wav=cache/f'voice-{i}.wav';ff('-i',voices[k],'-vn','-af','loudnorm=I=-16:TP=-2:LRA=7,aresample=48000,apad','-t',f'{n/fps:.9f}','-ac',2,'-c:a','pcm_s16le',wav);wavs.append(wav)
    al=concat('voices.txt',wavs); args=['-i',video,'-f','concat','-safe','1','-i',al]
    if music and a.bgm_volume>0:
        tracks=[]
        for i,m in enumerate(music):
            path=cache/f'music-{i}.wav';ff('-i',m,'-vn','-af','loudnorm=I=-20:TP=-2:LRA=11,aresample=48000','-ac',2,'-c:a','pcm_s16le',path);tracks.append(path)
        ml=concat('music.txt',tracks); fade=min(2,total/2)
        args+=['-stream_loop','-1','-f','concat','-safe','1','-i',ml,'-filter_complex',f'[1:a]asplit=2[v][side];[2:a]volume={a.bgm_volume},afade=t=in:d={fade},afade=t=out:st={total-fade}:d={fade}[m];[m][side]sidechaincompress=threshold=0.08:ratio=2:attack=30:release=400[duck];[v][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89:latency=1[a]','-map','0:v','-map','[a]']
    else: args+=['-map','0:v','-map','1:a']
    final=out/(root.name+'-v21'+('-preview' if a.preview else '')+('-sample' if a.limit else '')+'.mp4'); temp=final.with_suffix('.tmp.mp4')
    ff(*args,'-c:v','copy','-c:a','aac','-b:a','320k','-ar','48000','-t',f'{total:.9f}','-movflags','+faststart',temp);temp.replace(final)
    print(f'Output: {final}\nDuration: {total:.2f}s | Elapsed: {time.monotonic()-start:.2f}s')
if __name__=='__main__':
    try: main()
    except Exception as e: print(f'ERROR: {e}\nSee {log}',file=sys.stderr);sys.exit(1)
