from commons_search import search
from historical_library import search_library, used_images
from imagegen import key

def discover(p,e,period="",refresh=False):
    ids,_=used_images(p,key(p,e))
    subject=e.searchKeywords or e.heading
    local=search_library(subject,period,e.geography,e.heading,ids,30)
    try:
        result=search(subject,e.alternativeQueries,e.heading,period,e.geography,ids,30,refresh)
    except (RuntimeError,OSError,ValueError) as exc:
        if not local and not e.useMetMuseum:raise
        result={"candidates":[],"queries":[],"warnings":[str(exc)]}
    if e.useMetMuseum and (e.candidateId.startswith("met:") or not any(c["score"]>=45 for c in local+result["candidates"])):
        try:
            from museum_search import search_met
            result["candidates"].extend(search_met(subject,period,e.geography,e.heading,ids))
        except (RuntimeError,OSError,ValueError) as exc:result["warnings"].append("Met: "+str(exc))
    merged={c["id"]:c for c in result["candidates"]}
    merged.update({c["id"]:c for c in local})
    result["candidates"]=sorted(merged.values(),key=lambda c:(-c["score"],not c.get("library",False),c["id"]))
    return result
