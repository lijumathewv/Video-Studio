import os,sys,time,json,urllib.request,subprocess,threading,re,shutil,ctypes
from pathlib import Path
from types import SimpleNamespace
from finish import finish, probe
from output_policy import cache_key, validate, destination
import tempfile
ROOT=Path(__file__).resolve().parent.parent
BACKEND='windows' if os.name=='nt' else 'linux'
URL=os.getenv('STUDIO_URL','http://127.0.0.1:8766' if BACKEND=='windows' else 'http://web:8765')+'/api/'
from storage import ROOT as PROJECTS, locate
def api(path,data=None):
    req=urllib.request.Request(URL+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=10) as r:return json.load(r)
host_metrics={}
def monitor():
    import psutil
    class Input(ctypes.Structure):_fields_=[('cbSize',ctypes.c_uint),('dwTime',ctypes.c_uint)]
    since=None
    global host_metrics
    while True:
        try:
            cpu=psutil.cpu_percent(interval=1); ram=psutil.virtual_memory().available/2**30; battery=psutil.sensors_battery(); ac=battery is None or battery.power_plugged
            i=Input(ctypes.sizeof(Input),0);ok=ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i));idle=((ctypes.windll.kernel32.GetTickCount()-i.dwTime)&0xffffffff)/1000 if ok else 0
            good=cpu<20 and ram>=4 and ac;since=(since or time.monotonic()) if good else None
            waited=time.monotonic()-since if since else 0
            host_metrics=dict(cpu=cpu,ram=ram,ac=ac,idle=idle,waited=waited,ready=bool(waited>=300 and idle>=300))
            api('host',host_metrics)
        except Exception as e:print('Monitor:',e,flush=True)
        time.sleep(9)
def execute_tts(j):
    from tts import Entry, generate, stem
    jid=j['id'];p=locate(j['project']);s=j['settings'];stop=threading.Event();cancel=threading.Event()
    def update(**kw):return api('worker/update/'+jid,kw)
    def beat():
        while not stop.wait(5):
            try:
                state=update()
                if state.get('cancel') or state.get('status')!='running':cancel.set()
            except Exception:pass
    threading.Thread(target=beat,daemon=True).start()
    try:
        update(stage='narration')
        for i,row in enumerate(s['entries']):
            if cancel.is_set():raise RuntimeError('Cancelled')
            e=Entry(**row);d=generate(p,e,s['voice'],s['speed'],s['replace'],cancel.is_set)
            j['lines'].append(f'{stem(p.name,e)}.m4a | {d:.2f}s');update(current=i+1,lines=j['lines'])
        update(status='completed',stage='completed',finished=time.time())
    except Exception as e:
        j['lines'].append(str(e));update(status='cancelled' if cancel.is_set() else 'failed',lines=j['lines'],finished=time.time())
    finally:stop.set()
def execute_images(j):
    from imagegen import Entry,generate,key
    p=locate(j['project']);s=j['settings'];stop=threading.Event();cancel=threading.Event()
    def update(**kw):return api('worker/update/'+j['id'],kw)
    def beat():
        while not stop.wait(5):
            try:
                state=update()
                if state.get('cancel') or state.get('status')!='running':cancel.set()
            except Exception:pass
    threading.Thread(target=beat,daemon=True).start()
    try:
        update(stage='image generation')
        failed=[]
        def log(line):
            j['lines'].append(line);update(lines=j['lines'])
        for i,row in enumerate(s['entries']):
            if cancel.is_set():raise RuntimeError('Cancelled')
            e=Entry(**row)
            try:
                log('Processing '+key(p,e))
                generate(p,e,s['ratio'],cancel.is_set,s.get('visualMethod','cloud'),s.get('period',''),s.get('refreshSearch',False),s.get('visualTab')=='nonai',log)
                log(key(p,e)+' generated')
            except Exception as exc:
                if cancel.is_set() or s.get('visualTab')!='nonai':raise
                failed.append(key(p,e));log(key(p,e)+' FAILED: '+str(exc))
            update(current=i+1,lines=j['lines'])
        if failed:log('FAILED ENTRIES: '+','.join(failed))
        update(status='failed' if failed else 'completed',stage='partial failure' if failed else 'completed',finished=time.time())
    except Exception as e:
        j['lines'].append(str(e));update(status='cancelled' if cancel.is_set() else 'failed',lines=j['lines'],finished=time.time())
    finally:stop.set()
def execute(j):
    if j.get('kind')=='imagegen':return execute_images(j)
    if j.get('kind')=='tts':return execute_tts(j)
    s=SimpleNamespace(**j['settings']);s.cpu=s.cpu or BACKEND=='linux';p=locate(j['project']);jid=j['id'];stop=threading.Event();cancel=threading.Event();proc=None
    def update(**kw):return api('worker/update/'+jid,kw)
    def heartbeat():
        while not stop.wait(5):
            try:
                state=update()
                if state.get('cancel') or state.get('status')!='running':cancel.set()
                if BACKEND=='windows' and proc and proc.poll() is None:
                    import psutil
                    for child in [psutil.Process(proc.pid),*psutil.Process(proc.pid).children(recursive=True)]:
                        try:child.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if host_metrics.get('idle',0)<300 else psutil.NORMAL_PRIORITY_CLASS)
                        except psutil.Error:pass
                if cancel.is_set() and proc and proc.poll() is None:
                    if BACKEND=='windows':subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True)
                    else:
                        import signal
                        os.killpg(proc.pid,signal.SIGTERM)
            except Exception:pass
    def report(line):
        j['lines']=(j['lines']+[line])[-500:];m=re.match(r'\[(\d+)/(\d+)\]',line)
        if m:j['current']=int(m[1])
        try:update(lines=j['lines'],current=j['current'])
        except Exception:pass
    threading.Thread(target=heartbeat,daemon=True).start()
    if BACKEND=='windows':ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        cache=p/'Cache'/'Main'; cache.mkdir(parents=True,exist_ok=True)
        key=cache_key(p,s,BACKEND,ROOT/'render_v21.py'); main=cache/(key+'.mp4')
        work=p/'Cache'/'Temporary'; work.mkdir(parents=True,exist_ok=True)
        tmp=tempfile.TemporaryDirectory(dir=work); stage=Path(tmp.name)
        cmd=[sys.executable,'-u',str(ROOT/'render_v21.py'),str(p),'--intensity',s.intensity,'--transition',str(s.transition),'--bgm-volume',str(s.bgm),'--limit',str(s.limit),'--work-dir',str(stage)]
        for flag in ('cpu','short','preview'):
            if getattr(s,flag):cmd.append('--'+flag)
        update(stage='main')
        if main.exists():
            try: validate(main)
            except Exception: main.unlink()
        if not main.exists():
            proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',**({'creationflags':0x4000} if BACKEND=='windows' else {'start_new_session':True}))
            for line in proc.stdout:report(line.rstrip())
            if proc.wait() or cancel.is_set():raise RuntimeError('Render interrupted')
            rendered=stage/(p.name+'-v21'+('-preview' if s.preview else '')+('-sample' if s.limit else '')+'.mp4')
            validate(rendered)
            if cache_key(p,s,BACKEND,ROOT/'render_v21.py')!=key:raise RuntimeError('Resources changed during render; retry')
            rendered.replace(main)
        else: report('Reusing validated main video cache')
        j['current']=j['total'];update(current=j['current'])
        update(stage='finishing')
        proc=subprocess.Popen([sys.executable,'-u',str(Path(__file__).with_name('finish_job.py')),str(main),str(p),json.dumps(vars(s)),jid,str(stage/'final.mp4')],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',**({'creationflags':0x4000} if BACKEND=='windows' else {'start_new_session':True}))
        for line in proc.stdout:report(line.rstrip())
        if proc.wait() or cancel.is_set():raise RuntimeError('Finishing interrupted')
        result=stage/'final.mp4'
        validate(result)
        if cancel.is_set() or update().get('cancel'):raise RuntimeError('Render cancelled')
        dest=destination(p,s);dest.parent.mkdir(exist_ok=True);result.replace(dest)
        update(status='completed',output=dest.name,finished=time.time())
    except Exception as e:report(str(e));update(status='cancelled' if cancel.is_set() else 'failed',finished=time.time())
    finally:
        stop.set()
        if "tmp" in locals():tmp.cleanup()
        if BACKEND=='windows':ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
def readiness():
    import cv2,numpy,PIL
    for exe in ('ffmpeg','ffprobe'):subprocess.run([exe,'-version'],stdout=subprocess.DEVNULL,check=True)
    enc=subprocess.check_output(['ffmpeg','-hide_banner','-encoders'],text=True)
    if 'libx264' not in enc:raise RuntimeError('libx264 unavailable')
    if not PROJECTS.is_dir():raise RuntimeError('Projects unavailable')
    api('jobs')
if BACKEND=='windows':threading.Thread(target=monitor,daemon=True).start()
ready=False
while True:
    try:
        if not ready:
            readiness();ready=True;print("Worker prerequisites verified",flush=True)
        j=api('worker/claim',{'backend':BACKEND})
        if j:execute(j)
    except Exception as e:print(e,flush=True)
    time.sleep(5)
