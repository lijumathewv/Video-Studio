"""Post-production, independent of the validated V21 renderer."""
import subprocess, math, json, wave, struct, tempfile, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

def probe(p):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
def font(size):
    for f in ['C:/Windows/Fonts/arial.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']:
        if Path(f).exists(): return ImageFont.truetype(f,size)
    return ImageFont.load_default(size=size)
def run(args):
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-y',*map(str,args)],check=True)
def finish(main,p,s,tag,log,target_path=None):
    meta=probe(main); v=next(x for x in meta['streams'] if x['codec_type']=='video'); w,h=v['width'],v['height']; duration=float(meta['format']['duration']); end=(s.end_short if s.short else s.end_long) if s.endcard else 0
    video_card=end and getattr(s,"endcard_type","auto")=="video"
    if video_card:
        cardmeta=probe(p/"EndCard/endcard.mp4"); end=float(cardmeta["format"]["duration"])
    if end and not video_card and not s.next_title.strip() and not s.custom_card: raise ValueError('Enter next video title or upload a custom EndCard')
    out=target_path or p/'Output'/f'{p.name}-v042-{"sample" if s.limit else "full"}-{tag}.mp4'; assets=p/'EndCard'; scale=w/1080
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tmp=Path(tmp); inputs=['-i',main]; filters=[]; vi='0:v'; ai='0:a'; idx=1
        if s.engagement:
            span=min(s.eng_duration,duration); start=duration-span; step=span/5
            # Transparent overlays, each state persists until the next click.
            for state in range(5):
                im=Image.new('RGBA',(w,h)); d=ImageDraw.Draw(im); bw=int(w*.78); bh=max(40,int(76*scale)); x=(w-bw)//2; y=int(h*s.overlay_y)-bh//2; gap=max(3,int(8*scale)); cell=(bw-3*gap)//4
                for k,label in enumerate(['Like','Share','Subscribe','Bell']):
                    xx=x+k*(cell+gap); active=k<state; txt=['Liked','Shared','Subscribed','Bell on'][k] if active else label
                    d.rounded_rectangle((xx,y,xx+cell,y+bh),radius=max(4,int(10*scale)),fill=(38,112,96,245) if active else ((180,35,35,245) if k==2 else (25,30,37,235)))
                    f=font(max(10,int(25*scale))); d.text((xx+cell/2,y+bh/2),txt,font=f,anchor='mm',fill='white')
                if s.cursor and state<4:
                    cx=x+state*(cell+gap)+cell//2; cy=y+bh-5; r=max(8,int(23*scale)); d.polygon([(cx,cy),(cx,cy+r),(cx+r//3,cy+r*2//3),(cx+r,cy+r*2//3)],fill='white',outline='black')
                path=tmp/f'overlay{state}.png'; im.save(path); inputs+=['-i',path]; nxt=f'ov{state}'; filters.append(f'[{vi}][{idx}:v]overlay=enable=\'gte(t,{start+state*step:.6f})*lt(t,{start+(state+1)*step:.6f})\'[{nxt}]'); vi=nxt; idx+=1
            if s.clicks:
                sound=tmp/'click.wav'; rate=48000
                with wave.open(str(sound),'wb') as f:
                    f.setparams((1,2,rate,0,'NONE','not compressed')); data=bytearray()
                    for i in range(int(span*rate)):
                        t=i/rate; k=int(t/step); dt=t-k*step; val=0 if k==0 or dt>.16 else .70*math.exp(-dt*35)*math.sin(2*math.pi*(1100 if k==4 else 650)*dt); data+=struct.pack('<h',int(val*32767))
                    f.writeframes(data)
                inputs+=['-i',sound]; filters.append(f'[{idx}:a]adelay={round(start*1000)}:all=1[click];[0:a][click]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[maina]'); ai='maina'; idx+=1
        if s.open_fade: filters.append(f'[{vi}]fade=t=in:d=0.8[opening]'); vi='opening'
        if video_card:
            inputs+=['-i',assets/'endcard.mp4']; ci=idx; idx+=1
            overlap=min(getattr(s,'endcard_overlap',1.2),duration/2,end/2) if getattr(s,'endcard_transition','dissolve')!='cut' else 0
            filters.append(f'[{vi}]format=yuv420p,setsar=1,setpts=PTS-STARTPTS,fps=30[mv];[{ci}:v]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p,setsar=1,setpts=PTS-STARTPTS,fps=30[cv]')
            if overlap>0:
                tr='fadeblack' if s.endcard_transition=='black' else 'fade'
                filters.append(f'[mv][cv]xfade=transition={tr}:duration={overlap}:offset={duration-overlap}[joined]')
            else: filters.append('[mv][cv]concat=n=2:v=1:a=0[joined]')
            vi='joined'; mode=getattr(s,'endcard_audio','original')
            if mode in ('original','both') and any(x['codec_type']=='audio' for x in cardmeta['streams']):
                filters.append(f'[{ci}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={end},asetpts=PTS-STARTPTS[ca]')
            else: filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={end}[ca]')
            ea='ca'; music=sorted(m for m in (p/'BGM').glob('*') if m.suffix.lower() in {'.mp3','.wav','.m4a','.aac','.flac'})
            if mode in ('bgm','both') and music:
                inputs+=['-stream_loop','-1','-i',music[0]]; filters.append(f'[{idx}:a]atrim=duration={end},asetpts=PTS-STARTPTS,volume={s.bgm},aformat=sample_rates=48000:channel_layouts=stereo[bg];[ca][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[ea]'); ea='ea'; idx+=1
            # Preserve both audio tracks during the visual overlap.
            filters.append(f'[{ai}]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=duration={duration}[ma];[{ea}]adelay={round((duration-overlap)*1000)}:all=1[tail];[ma][tail]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[joineda]'); ai='joineda'; end-=overlap
        elif end:
            card=Image.new('RGB',(w,h),'#211d18'); d=ImageDraw.Draw(card)
            if s.custom_card:
                card=ImageOps.fit(Image.open(assets/'custom.png').convert('RGB'),(w,h)); d=ImageDraw.Draw(card)
            else:
                d.text((w/2,h*.12),'INDIAN HISTORY',font=font(int(w*.035)),anchor='mm',fill='#d9bd81'); d.text((w/2,h*.22),'THE JOURNEY CONTINUES',font=font(int(w*.045)),anchor='mm',fill='#f5e6c8')
                d.text((w/2,h*.33),'NEXT CHAPTER  '+s.next_id,font=font(int(w*.032)),anchor='mm',fill='#d9bd81')
                f=font(int(w*.045)); lines=[]; line=''
                for word in s.next_title.split():
                    if line and d.textlength(line+' '+word,font=f)>w*.84: lines.append(line); line=word
                    else: line=(line+' '+word).strip()
                if line: lines.append(line)
                if len(lines)>5: raise ValueError('Next video title too long for template')
                for i,line in enumerate(lines): d.text((w/2,h*.42+i*h*.055),line,font=f,anchor='mm',fill='white')
                d.text((w/2,h*.85),'WATCH NEXT',font=font(int(w*.04)),anchor='mm',fill='#d9bd81')
            path=tmp/'card.png'; card.save(path); inputs+=['-loop','1','-framerate','30','-t',str(end),'-i',path]; filters.append(f'[{idx}:v]format=yuv420p,setsar=1[card]'); idx+=1
            filters.append(f'[{vi}]format=yuv420p,setsar=1[mainv];[mainv][card]concat=n=2:v=1:a=0[joined]'); vi='joined'
            music=sorted((p/'BGM').glob('*')); music=[m for m in music if m.suffix.lower() in {'.mp3','.wav','.m4a','.aac','.flac'}]
            if music and s.bgm>0:
                inputs+=['-stream_loop','-1','-i',music[0]]; filters.append(f'[{idx}:a]atrim=duration={end},asetpts=PTS-STARTPTS,volume={s.bgm},afade=t=in:d=0.5,afade=t=out:st={max(0,end-3)}:d={min(3,end)},aformat=sample_rates=48000:channel_layouts=stereo[enda]')
            else: filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={end}[enda]')
            filters.append(f'[{ai}]aformat=sample_rates=48000:channel_layouts=stereo[ma];[ma][enda]concat=n=2:v=0:a=1[joineda]'); ai='joineda'
        if s.close_fade and not video_card: filters.append(f'[{vi}]fade=t=out:st={max(0,duration+end-1.5)}:d={min(1.5,duration+end)}[closing]'); vi='closing'
        filters.append(f'[{vi}]null[vout]'); filters.append(f'[{ai}]anull[aout]')
        args=[*inputs,'-filter_complex_threads','1','-filter_complex',';'.join(filters),'-map','[vout]','-map','[aout]','-t',str(duration+end),'-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart']; target=out.with_suffix('.tmp.mp4')
        log('Finishing effects and EndCard')
        try:
            if s.cpu: raise RuntimeError('CPU selected')
            run([*args,'-c:v','h264_qsv','-global_quality','20',target])
        except (RuntimeError,subprocess.CalledProcessError): run([*args,'-c:v','libx264','-preset','veryfast','-crf','18',target])
        target.replace(out)
    return out
