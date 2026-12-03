"""Deterministic local educational graphics. Content must be supplied by author."""
import io
from PIL import Image, ImageDraw, ImageFont
def render(e,ratio,method):
    w,h=(1920,1080) if ratio=="16:9" else (1080,1920)
    im=Image.new("RGB",(w,h),"#18232b")
    d=ImageDraw.Draw(im)
    font=lambda size:ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",size)
    data=e.visualData
    items=data.get("items",[])
    if not isinstance(items,list) or not 2<=len(items)<=6:raise ValueError("Supply 2 to 6 ordered visualData.items")
    d.rectangle((int(w*.04),int(h*.04),int(w*.96),int(h*.96)),outline="#b99a64",width=3)
    top=int(h*.36); step=int(h*.55/len(items)); left=int(w*.12)
    for i,item in enumerate(items):
        if not isinstance(item,dict):raise ValueError("Invalid graphic item")
        label=item.get("label",""); detail=item.get("detail","")
        if not isinstance(label,str) or not label.strip() or not isinstance(detail,str):raise ValueError("Supply label and detail")
        y=top+i*step
        d.rounded_rectangle((left,y,int(w*.88),y+step-10),radius=12,fill="#293b46")
        if method=="historical_timeline":
            d.ellipse((left-30,y+12,left-10,y+32),fill="#d6b77e")
            if i<len(items)-1:d.line((left-20,y+32,left-20,y+step+12),fill="#d6b77e",width=3)
        for j,(value,size,color) in enumerate([(label,int(w*.025),"#e6c98e"),(detail,int(w*.019),"white")]):
            f=font(size)
            if d.textlength(value,font=f)>w*.70:raise ValueError("Graphic item text too long")
            yy=y+8+j*int(w*.032)
            if yy+size>y+step-10:raise ValueError("Too many items for aspect ratio")
            d.text((left+20,yy),value,font=f,fill=color)
    b=io.BytesIO();im.save(b,format="PNG")
    return b.getvalue(),dict(method=method,source="Author-supplied structured data",license="Original",title=e.heading)
