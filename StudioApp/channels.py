import re
from storage import ensure_channel, ROOT
from queue_store import connect
from fastapi import HTTPException
DEFAULT='indian-history'
def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS channels (id TEXT PRIMARY KEY,name TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS channel_projects (project TEXT PRIMARY KEY,channel TEXT NOT NULL)')
    c.execute('INSERT OR IGNORE INTO channels VALUES (?,?)',(DEFAULT,'Indian History'))
def listing():
    with connect() as c:
        init(c)
        for f in ROOT.glob('*/channel.json'):
            import json
            d=json.loads(f.read_text(encoding='utf8'))
            if d['id']==f.parent.name:c.execute('INSERT OR IGNORE INTO channels VALUES (?,?)',(d['id'],d['name']))
        rows=[dict(id=a,name=b) for a,b in c.execute('SELECT id,name FROM channels ORDER BY name')]
        for row in rows:ensure_channel(row['id'],row['name'])
        return rows
def create(name):
    name=name.strip(); k=re.sub(r'[^a-z0-9]+','-',name.lower()).strip('-')
    if not k or len(name)>100:raise HTTPException(400,'Enter a valid channel name')
    with connect() as c:
        init(c)
        if c.execute('SELECT 1 FROM channels WHERE id=?',(k,)).fetchone():raise HTTPException(409,'Channel already exists')
        c.execute('INSERT INTO channels VALUES (?,?)',(k,name))
    ensure_channel(k,name)
    return dict(id=k,name=name)
def require(k):
    if k not in {x['id'] for x in listing()}:raise HTTPException(404,'Channel not found')
def assign(pid,k):
    require(k)
    with connect() as c:
        init(c);c.execute('INSERT OR REPLACE INTO channel_projects VALUES (?,?)',(pid,k))
def channel(pid):
    with connect() as c:
        init(c);r=c.execute('SELECT channel FROM channel_projects WHERE project=?',(pid,)).fetchone();return r[0] if r else DEFAULT
