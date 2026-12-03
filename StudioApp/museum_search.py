"""Met Open Access: only explicitly public-domain objects with images."""
import json
import urllib.parse
from visuals import request
from commons_search import relevance
BASE="https://collectionapi.metmuseum.org/public/collection/v1/"
def search_met(subject,period="",geography="",heading="",exclude=()):
    ids=json.loads(request(BASE+"search?"+urllib.parse.urlencode({"q":subject,"hasImages":"true"}),2000000)).get("objectIDs") or []
    out=[]
    for oid in ids[:8]:
        key="met:"+str(oid)
        if key in exclude:continue
        obj=json.loads(request(BASE+"objects/"+str(int(oid)),2000000))
        url=obj.get("primaryImageSmall") or obj.get("primaryImage","")
        if obj.get("isPublicDomain") is not True or not url.startswith("https://images.metmuseum.org/"):continue
        c=dict(id=key,title=obj.get("title",""),description=" ".join(str(obj.get(k) or "") for k in ("objectDate","culture","country","region","medium","period")),creator=obj.get("artistDisplayName") or "The Metropolitan Museum of Art",license="CC0",license_url="https://creativecommons.org/publicdomain/zero/1.0/",source="https://www.metmuseum.org/art/collection/search/"+str(oid),url=url,width=0,height=0,changes="Cropped and text overlay added",provider="met")
        c["score"]=relevance(c,subject,period,geography,heading)
        out.append(c)
    return out
