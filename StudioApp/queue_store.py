import sqlite3, os, json, time
from pathlib import Path
DB=Path(os.environ.get('STUDIO_DB',str(Path(__file__).with_name('studio.sqlite3'))))
class ClosingConnection(sqlite3.Connection):
    def __exit__(self,exc_type,exc_value,traceback):
        try:return super().__exit__(exc_type,exc_value,traceback)
        finally:self.close()
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=30,factory=ClosingConnection); c.execute('CREATE TABLE IF NOT EXISTS render_jobs (id TEXT PRIMARY KEY, data TEXT)'); c.execute('CREATE TABLE IF NOT EXISTS host (id INTEGER PRIMARY KEY,data TEXT)'); return c
def put(j):
    with connect() as c:c.execute('INSERT OR REPLACE INTO render_jobs VALUES (?,?)',(j['id'],json.dumps(j)))
def all_jobs():
    with connect() as c:return [json.loads(r[0]) for r in c.execute('SELECT data FROM render_jobs ORDER BY rowid')]
def claim(backend,ready,available=True):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); jobs=[json.loads(r[0]) for r in c.execute('SELECT data FROM render_jobs ORDER BY rowid')]
        if any(j['status']=='running' for j in jobs):return
        for j in jobs:
            s=j['settings']; desired=s.get('backend','windows')
            safe_to_start=available or backend!='windows'
            if j['status']=='queued' and desired==backend and safe_to_start and (ready or s.get('mode')=='immediate'):
                j.update(status='running',started=time.time(),heartbeat=time.time(),backend=backend);c.execute('UPDATE render_jobs SET data=? WHERE id=?',(json.dumps(j),j['id']));return j
class Jobs:
    def values(self):return all_jobs()
    def __contains__(self,k):return any(j['id']==k for j in all_jobs())
    def __getitem__(self,k):return next(j for j in all_jobs() if j['id']==k)
