import os,re,json
from pathlib import Path
ROOT=Path(os.getenv('STUDIO_PROJECTS',str(Path(__file__).resolve().parent.parent/'Projects')))
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}')
CHANNEL=re.compile(r'[a-z0-9][a-z0-9-]{0,99}')
def channel_dir(k):
    if not CHANNEL.fullmatch(k):raise ValueError('Invalid channel')
    p=ROOT/k
    if p.resolve().parent!=ROOT.resolve():raise ValueError('Invalid channel path')
    return p

def ensure_channel(k,name):
    p=channel_dir(k);(p/'Projects').mkdir(parents=True,exist_ok=True);(p/'Assets').mkdir(exist_ok=True)
    f=p/'channel.json'
    if not f.exists():f.write_text(json.dumps(dict(id=k,name=name),indent=2),encoding='utf8')
    return p/'Projects'
def all_projects():
    if not ROOT.is_dir():return
    for c in sorted(ROOT.iterdir()):
        if not CHANNEL.fullmatch(c.name) or not c.is_dir() or c.is_symlink():continue
        d=c/'Projects'
        if not d.is_dir() or d.is_symlink():continue
        for p in sorted(d.iterdir()):
            if ID.fullmatch(p.name) and p.is_dir() and not p.is_symlink():yield p

def locate(pid):
    if not ID.fullmatch(pid):raise ValueError('Invalid project ID')
    matches=[p for p in all_projects() if p.name.casefold()==pid.casefold()]
    if len(matches)!=1:raise ValueError('Project missing or duplicate ID: '+pid)
    return matches[0]
