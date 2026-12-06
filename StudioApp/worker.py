import os,sys,time,json,urllib.request,subprocess,threading,re,shutil,ctypes,logging,atexit
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace
from finish import finish, probe
from output_policy import cache_key, validate, destination
import tempfile
ROOT=Path(__file__).resolve().parent.parent
BACKEND='windows' if os.name=='nt' else 'linux'
URL=os.getenv('STUDIO_URL','http://127.0.0.1:8766' if BACKEND=='windows' else 'http://web:8765')+'/api/'
from storage import ROOT as PROJECTS, locate
WORKER_STARTED=time.time()
MIN_AVAILABLE_RAM_GIB=max(.5,float(os.getenv('STUDIO_MIN_AVAILABLE_RAM_GIB','2.0')))
logger=logging.getLogger('video-studio-worker')
logger.setLevel(logging.INFO)
try:
    log_dir=Path(os.environ.get('STUDIO_DB',str(ROOT/'StudioApp'/'studio.sqlite3'))).parent/'Logs'
    log_dir.mkdir(parents=True,exist_ok=True)
    handler=RotatingFileHandler(log_dir/f'{BACKEND}-worker.log',maxBytes=5*1024*1024,backupCount=5,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s process_id=%(process)d %(message)s'))
    logger.addHandler(handler)
except Exception:
    logging.basicConfig(level=logging.INFO)
def log_event(message,level=logging.INFO):
    logger.log(level,message)
    print(message,flush=True)
atexit.register(lambda: logger.info('worker shutdown process_id=%s',os.getpid()))
def api(path,data=None):
    req=urllib.request.Request(URL+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=10) as r:return json.load(r)
host_metrics={};capabilities={'qsv':False,'cpu_fallback':True};monitor_initialized=threading.Event()
def retry_delay(failures):return min(60,max(5,5*(2**min(max(0,failures-1),4))))
def qsv_probe(encoders):
    if 'h264_qsv' not in encoders:return False,'encoder not listed'
    command=['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=black:s=128x72:r=1','-frames:v','1','-vf','format=nv12','-c:v','h264_qsv','-f','null','-']
    try:
        result=subprocess.run(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,timeout=20)
        if result.returncode==0:return True,''
        return False,(result.stderr or 'QSV probe failed').strip()[-500:]
    except Exception as exc:return False,str(exc)[-500:]
def monitor():
    import psutil
    class Input(ctypes.Structure):_fields_=[('cbSize',ctypes.c_uint),('dwTime',ctypes.c_uint)]
    since=None;failures=0
    global host_metrics
    while True:
        try:
            cpu=psutil.cpu_percent(interval=1); ram=psutil.virtual_memory().available/2**30; battery=psutil.sensors_battery(); ac=battery is None or battery.power_plugged
            i=Input(ctypes.sizeof(Input),0);ok=ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i));idle=((ctypes.windll.kernel32.GetTickCount()-i.dwTime)&0xffffffff)/1000 if ok else 0
            memory_ok=ram>=MIN_AVAILABLE_RAM_GIB
            good=cpu<20 and ram>=4 and ac;since=(since or time.monotonic()) if good else None
            waited=time.monotonic()-since if since else 0
            host_metrics=dict(cpu=cpu,ram=ram,ac=ac,idle=idle,waited=waited,ready=bool(waited>=300 and idle>=300),available=memory_ok,memory_ok=memory_ok,memory_threshold_gib=MIN_AVAILABLE_RAM_GIB,maintenance=False,backend_online=True,reconnect_failures=failures,worker_pid=os.getpid(),supervisor_pid=int(os.getenv('STUDIO_SUPERVISOR_PID','0') or 0),worker_started=WORKER_STARTED,**capabilities)
            api('host',host_metrics)
            monitor_initialized.set()
            if failures:log_event(f'Backend heartbeat restored after {failures} failures')
            failures=0
        except Exception as e:
            failures+=1
            if failures==1 or failures%6==0:log_event(f'Backend heartbeat unavailable attempt={failures}: {e}',logging.WARNING)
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
        metrics=dict(requested=len(s['entries']),successful=0,failed=0,historical_retrieval=0,local_generation=0,fallback_count=0)
        results=[]
        update(stage='image generation',metrics=metrics,results=results)
        failed=[]
        def log(line):
            j['lines'].append(line);update(lines=j['lines'])
        for i,row in enumerate(s['entries']):
            if cancel.is_set():raise RuntimeError('Cancelled')
            e=Entry(**row)
            requested=e.visualMethod if e.visualMethod!='inherit' else s.get('visualMethod','cloud')
            try:
                log('Processing '+key(p,e))
                provenance=generate(p,e,s['ratio'],cancel.is_set,s.get('visualMethod','cloud'),s.get('period',''),s.get('refreshSearch',False),s.get('visualTab')=='nonai',log,s.get('sourcePriorities'),s.get('fallbackMethods'),s.get('visualTemplate'))
                actual=provenance.get('actual_method') or provenance.get('method') or requested
                provider=provenance.get('provider') or actual
                fallback=bool(provenance.get('fallback'))
                metrics['successful']+=1
                metrics['fallback_count']+=int(fallback)
                if provider in {'commons','met','smithsonian','multiple'} or provenance.get('library'):metrics['historical_retrieval']+=1
                if actual in {'fact_card','historical_timeline','historical_map','historical_collage','comparison_graphic'}:metrics['local_generation']+=1
                results.append(dict(key=key(p,e),status='completed',requestedMethod=requested,actualMethod=actual,provider=provider,fallback=fallback,fallbackReason=provenance.get('fallback_reason',''),source=provenance.get('source',''),failureReason=''))
                log(key(p,e)+' generated')
            except Exception as exc:
                if cancel.is_set() or s.get('visualTab')!='nonai':raise
                failed.append(key(p,e));metrics['failed']+=1
                results.append(dict(key=key(p,e),status='failed',requestedMethod=requested,actualMethod='',provider='',fallback=False,fallbackReason='',source='',failureReason=str(exc)))
                log(key(p,e)+' FAILED: '+str(exc))
            update(current=i+1,lines=j['lines'],metrics=metrics,results=results)
        if failed:log('FAILED ENTRIES: '+','.join(failed))
        status='failed' if len(failed)==len(s['entries']) else 'partial_failure' if failed else 'completed_with_fallbacks' if metrics['fallback_count'] else 'completed'
        update(status=status,stage=status,metrics=metrics,results=results,finished=time.time())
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
    qsv,error=qsv_probe(enc)
    capabilities.update(qsv=qsv,qsv_encoder_listed='h264_qsv' in enc,qsv_probe_error=error,cpu_fallback=True)
    log_event(f"Capabilities qsv={qsv} qsv_encoder_listed={capabilities['qsv_encoder_listed']} cpu_fallback={capabilities['cpu_fallback']}"+(f' qsv_probe_error={error}' if error else ''))
    if not PROJECTS.is_dir():raise RuntimeError('Projects unavailable')
    api('jobs')
def main():
    log_event(f'Worker startup backend={BACKEND} python={sys.executable} url={URL[:-5]} minimum_available_ram_gib={MIN_AVAILABLE_RAM_GIB}')
    if BACKEND=='windows':
        threading.Thread(target=monitor,daemon=True).start()
        while not monitor_initialized.wait(15):log_event('Waiting for initial Windows resource sample before claiming work',logging.WARNING)
    ready=False;failures=0
    while True:
        try:
            if not ready:
                readiness();ready=True;log_event('Worker prerequisites verified')
            j=api('worker/claim',{'backend':BACKEND})
            if failures:log_event(f'Backend job connection restored after {failures} failures')
            failures=0
            if j:execute(j)
            time.sleep(5)
        except Exception as e:
            failures+=1
            delay=retry_delay(failures)
            if failures==1 or failures%6==0:log_event(f'Worker reconnect attempt={failures} delay_seconds={delay}: {e}',logging.WARNING)
            time.sleep(delay)

if __name__=='__main__':main()
