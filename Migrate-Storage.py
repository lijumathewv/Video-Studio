"""Offline, copy-only migration. Stop all workers and web before running."""
import argparse,sqlite3,shutil,json,hashlib,re
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--old-data',required=True);p.add_argument('--old-projects',required=True);p.add_argument('--data',required=True);p.add_argument('--projects',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
old,src,dst,root=map(lambda x:Path(x).resolve(),[a.old_data,a.old_projects,a.data,a.projects])
if not (old/'studio.sqlite3').is_file() or not src.is_dir():raise SystemExit('Legacy database or projects missing')
if any(x==y or x.is_relative_to(y) or y.is_relative_to(x) for i,x in enumerate([old,src,dst,root]) for y in [old,src,dst,root][i+1:]):raise SystemExit('Storage paths must be separate')
if dst.exists() or root.exists():raise SystemExit('Destination already exists; use empty, nonexistent destination paths')
with sqlite3.connect(old/'studio.sqlite3') as c:
    names=dict(c.execute('SELECT id,name FROM channels'));names.setdefault('indian-history','Indian History')
    mapping=dict(c.execute('SELECT project,channel FROM channel_projects'))
    if any(json.loads(r[0])['status'] in ('queued','running') for r in c.execute('SELECT data FROM render_jobs')):raise SystemExit('Active jobs remain; finish or cancel first')
plan=[];seen=set()
for f in src.iterdir():
    if not f.is_dir() or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',f.name):continue
    k=mapping.get(f.name,'indian-history')
    if k not in names or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}',k) or f.name.casefold() in seen:raise SystemExit('Invalid channel or duplicate project')
    seen.add(f.name.casefold());plan.append((f,root/k/'Projects'/f.name))
for k in names:
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}',k):raise SystemExit('Invalid channel ID')
for f,t in plan:print(f,'->',t)
if not a.apply:raise SystemExit('Dry run only. Add --apply to copy. Original files will remain.')
def digest(f):
    with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def verify(s,t):
    for f in s.rglob('*'):
        if f.is_file() and digest(f)!=digest(t/f.relative_to(s)):raise RuntimeError('Verification failed: '+str(f))
for f in [old,src]:
    if any(x.is_symlink() for x in f.rglob('*')):raise SystemExit('Symbolic links require manual migration')
shutil.copytree(old,dst);verify(old,dst)
for k,n in names.items():
    d=root/k;(d/'Projects').mkdir(parents=True);(d/'Assets').mkdir();(d/'channel.json').write_text(json.dumps({'id':k,'name':n},indent=2),encoding='utf8')
for f,t in plan:shutil.copytree(f,t);verify(f,t)
print('Migration verified. Originals retained. Configure .env before starting v0.6.6.')
