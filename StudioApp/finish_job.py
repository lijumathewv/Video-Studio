import sys,json
from pathlib import Path
from types import SimpleNamespace
from finish import finish
if __name__=="__main__":
    finish(Path(sys.argv[1]),Path(sys.argv[2]),SimpleNamespace(**json.loads(sys.argv[3])),sys.argv[4],lambda x:print(x,flush=True),Path(sys.argv[5]))
