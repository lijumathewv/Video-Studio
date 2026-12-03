"""No paid API calls. Commons retrieval uses conservative license filtering."""
import json,urllib.request,urllib.parse,io
from PIL import Image,ImageDraw,ImageFont,ImageOps
UA='VideoStudio/0.6.7 (local documentary production; Wikimedia Commons API)'
def request(url,limit):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=45) as r:
        data=r.read(limit+1)
        if len(data)>limit:raise RuntimeError('Response too large')
        return data
def commons(query):
    if not query.strip():raise RuntimeError('Enter historical search keywords')
    import re,html
    queries=list(dict.fromkeys([query.strip(), ' '.join(query.split()[:5]), ' '.join(query.split()[:3])]))
    for q in queries:
        params=dict(action='query',generator='search',gsrsearch=q,gsrnamespace=6,gsrlimit=30,prop='imageinfo',iiprop='url|extmetadata|mime',iiurlwidth=1920,format='json')
        result=json.loads(request('https://commons.wikimedia.org/w/api.php?'+urllib.parse.urlencode(params),8000000))
        for page in sorted(result.get('query',{}).get('pages',{}).values(),key=lambda p:p.get('index',999)):
            i=page.get('imageinfo',[{}])[0];m=i.get('extmetadata',{});get=lambda k:html.unescape(re.sub('<[^>]+>','',m.get(k,{}).get('value',''))).strip()
            license=get('LicenseShortName');url=i.get('thumburl',i.get('url',''));license_url=get('LicenseUrl');creator=get('Artist')
            public=license in ('Public domain','CC0','CC0 1.0')
            attribution=bool(re.fullmatch(r'CC BY (?:2.0|2.5|3.0|4.0)',license) and creator and license_url.startswith('https://creativecommons.org/licenses/by/'))
            if not (public or attribution) or not url.startswith('https://upload.wikimedia.org/') or i.get('mime') not in ('image/jpeg','image/png'):continue
            return request(url,30000000),dict(source=i.get('descriptionurl'),creator=creator,license=license,query=q,title=page.get('title'),license_url=license_url,changes='Cropped and text overlay added',attribution_required=attribution)
    raise RuntimeError('No eligible public-domain, CC0 or CC BY image found; revise keywords or use fact card')
def fact_card(e,ratio):
    w,h=(1920,1080) if ratio=='16:9' else (1080,1920)
    im=Image.new('RGB',(w,h),'#252b30');d=ImageDraw.Draw(im)
    d.rectangle((int(w*.05),int(h*.05),int(w*.95),int(h*.95)),outline='#b99a64',width=4)
    d.line((int(w*.08),int(h*.48),int(w*.92),int(h*.48)),fill='#b99a64',width=4)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',int(w*.028))
    d.text((int(w*.08),int(h*.55)), 'HISTORICAL CONTEXT',font=font,fill='#d6b77e')
    buf=io.BytesIO();im.save(buf,format='PNG');return buf.getvalue(),dict(source='Original programmatic graphic',license='Original',method='fact_card')
