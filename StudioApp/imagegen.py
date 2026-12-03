import os,json,hashlib,tempfile,urllib.request,urllib.parse,urllib.error,textwrap
from pathlib import Path
from PIL import Image,ImageOps,ImageDraw,ImageFont
from pydantic import BaseModel,Field
from typing import Literal
class Entry(BaseModel):
    sceneTitle:str=""
    visualMethod:Literal["inherit","cloud","commons","fact_card","historical_timeline","comparison_graphic"]="inherit"
    visualData:dict=Field(default_factory=dict)
    searchKeywords:str=""
    alternativeQueries:str=Field("",max_length=2000)
    geography:str=Field("",max_length=200)
    factCardFallback:bool=False
    useMetMuseum:bool=False
    candidateId:str=Field("",pattern=r"^(?:(?:met:)?[0-9]+)?$")
    scene:int=Field(ge=1,le=9999)
    image:int=Field(ge=1,le=3)
    heading:str=Field('',max_length=120)
    subheading:str=Field('',max_length=240)
    imagePrompt:str=Field(min_length=1,max_length=4000)
    text:str=''
    animation:str='static'
class Production(BaseModel):
    visualMethod:Literal["cloud","commons","fact_card","historical_timeline","comparison_graphic"]="commons"
    schemaVersion:str="1.0"
    period:str=""
    language:str="en"
    videoId:str
    title:str=''
    videoType:Literal['long','short']='long'
    aspectRatio:Literal['16:9','9:16']='16:9'
    voice:str='bm_george'
    speed:float=Field(.95,ge=.75,le=1.25)
    entries:list[Entry]=Field(max_length=10000)
class Generate(BaseModel):
    scope:Literal['missing','selected','all']='missing'
    selected:list[str]=Field(default_factory=list)
    visualTab:Literal['nonai','ai']|None=None
    confirmed:bool=False
    refreshSearch:bool=False
    mode:Literal['idle','immediate']='immediate'
def key(p,e):return f'{p.name}.{e.scene:02}.{e.image:02}'
def atomic_json(p,data):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=p.parent,delete=False) as f:
        json.dump(data,f,ensure_ascii=False,indent=2);name=f.name
    Path(name).replace(p)
def load(p):
    f=p/'Production.json';return Production(**json.loads(f.read_text(encoding='utf8'))) if f.exists() else None
def existing(p,e):return [f for f in (p/'Images').glob('*') if f.is_file() and f.stem.lower()==key(p,e).lower() and f.suffix.lower() in {'.png','.jpg','.jpeg','.webp'}]
def fingerprint(e,ratio,method="cloud"):return hashlib.sha256(json.dumps([e.imagePrompt,e.heading,e.subheading,ratio,e.visualMethod,e.searchKeywords,e.alternativeQueries,e.geography,e.candidateId,e.factCardFallback,e.useMetMuseum,e.visualData,method],ensure_ascii=False).encode()).hexdigest()
def records(p):
    f=p/'ImageGenerated.json';return json.loads(f.read_text(encoding='utf8')) if f.exists() else {}
def status(p,e,ratio,method="cloud"):
    old=existing(p,e);r=records(p).get(key(p,e),{})
    if not old:return 'missing'
    return 'approved' if r.get('approved') and r.get('key')==fingerprint(e,ratio,method) and len(old)==1 and r.get('sha')==hashlib.sha256(old[0].read_bytes()).hexdigest() else 'review'
def overlay(im,e,ratio):
    w,h=(1920,1080) if ratio=='16:9' else (1080,1920)
    im=ImageOps.fit(im.convert('RGB'),(w,h));draw=ImageDraw.Draw(im,'RGBA')
    fontpath='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    y=int(h*.09); left=int(w*.08); maxw=int(w*.78)
    for text,size in [(e.heading,int(w*.043)),(e.subheading,int(w*.025))]:
        if not text:continue
        font=ImageFont.truetype(fontpath,size);lines=[];line=''
        for word in text.split():
            candidate=(line+' '+word).strip()
            if line and draw.textlength(candidate,font=font)>maxw:lines.append(line);line=word
            else:line=candidate
        if line:lines.append(line)
        for line in lines:
            if draw.textlength(line,font=font)>maxw:raise ValueError('Overlay word too long')
            draw.rectangle((left-12,y-4,left+draw.textlength(line,font=font)+12,y+size+12),fill=(0,0,0,175));draw.text((left,y),line,font=font,fill='white');y+=int(size*1.35)
        y+=12
    return im

def generate(p,e,ratio,cancel,method="cloud",period="",refresh=False,nonai=False,log=print):
    from providers import fetch
    old=existing(p,e);name=key(p,e)+'.png';target=p/'Images'/name
    if any(f!=target for f in old):raise RuntimeError('Archive alternate-format image before regeneration')
    from visuals import commons,fact_card
    default_method=method
    method=e.visualMethod if e.visualMethod!="inherit" else method
    provenance={}
    if nonai and method not in ("commons","fact_card","historical_timeline","comparison_graphic"):raise RuntimeError("Non-AI job cannot use cloud providers")
    if method=="commons":
        from historical_library import acquire
        from historical_candidates import discover
        try:
            result=discover(p,e,period,refresh)
        except (RuntimeError,OSError,ValueError) as exc:
            if not e.factCardFallback or e.candidateId or cancel():raise
            result={"queries":[],"candidates":[],"warnings":[str(exc)]}
        log("Queries: "+str(result["queries"])+"; eligible candidates: "+str(len(result["candidates"])))
        for warning in result.get("warnings",[]):log("Search warning: "+warning)
        candidates=result["candidates"]
        if e.candidateId:candidates=[c for c in candidates if c["id"]==e.candidateId]
        if not e.candidateId:
            for c in candidates:
                if c["score"]<45:log("Rejected "+c["id"]+" ("+c["title"]+"): relevance "+str(c["score"])+" below 45")
            candidates=[c for c in candidates if c["score"]>=45]
        for candidate in candidates:
            if cancel():raise RuntimeError("Cancelled")
            try:
                data,provenance=acquire(candidate,p,key(p,e),cancel);break
            except (ValueError,OSError,RuntimeError) as exc:
                if cancel():raise
                log("Rejected "+candidate["id"]+": "+str(exc))
                continue
        else:
            if e.factCardFallback and not e.candidateId:
                log("No eligible candidate; explicit fact card fallback enabled")
                data,provenance=fact_card(e,ratio)
            else:raise RuntimeError("No usable historical candidate; revise keywords or select another image")
    elif method in ("historical_timeline","comparison_graphic"):
        from local_graphics import render
        data,provenance=render(e,ratio,method)
    elif method=="fact_card":data,provenance=fact_card(e,ratio)
    elif method=="cloud":data=fetch(p.name,e,ratio)
    else:raise RuntimeError("Unknown visual method")
    import io
    with Image.open(io.BytesIO(data)) as im:
        im.load(); original=im.convert('RGB'); final=overlay(original,e,ratio)
    if cancel():raise RuntimeError('Cancelled')
    (p/'OriginalImages').mkdir(exist_ok=True);(p/'Images').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=p) as d:
        a=Path(d)/'original.png';b=Path(d)/'final.png';original.save(a);final.save(b)
        digest=hashlib.sha256(b.read_bytes()).hexdigest();a.replace(p/'OriginalImages'/name);b.replace(target)
    r=records(p);r[key(p,e)]={'key':fingerprint(e,ratio,default_method),'sha':digest,'approved':False,'provenance':provenance};atomic_json(p/'ImageGenerated.json',r)

    from historical_library import export_attribution
    export_attribution(p)
