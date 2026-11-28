import os, requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps
W,H=1080,1350
GOLD,WHITE=(212,175,55),(255,255,255)
DIGITS=str.maketrans("0123456789","٠١٢٣٤٥٦٧٨٩")
def render_ayah_image(surah,ayah,background,font_path,image_path):
    url=f"https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/editions/quran-uthmani,ar.muyassar"
    r=requests.get(url,timeout=20); r.raise_for_status(); data=r.json()
    if data.get("status")!="OK" or len(data.get("data",[]))<2: raise ValueError("Quran text or tafsir unavailable")
    verse,tafsir=data["data"][:2]
    if verse.get("numberInSurah")!=ayah or not verse.get("text") or not tafsir.get("text"): raise ValueError("Quran text or tafsir mismatch")
    surah_name=verse["surah"]["name"]
    text=verse["text"].strip()
    if surah not in (1,9) and ayah==1:
        words=text.split()
        basmala_prefix=("بِسْمِ", "ٱللَّهِ", "ٱلرَّحْمَٰنِ", "ٱلرَّحِيمِ")
        if len(words)>=4 and tuple(words[:4])==basmala_prefix:
            text=" ".join(words[4:]).strip()
        elif text.startswith("بِسْمِ"):
            raise ValueError("Unexpected basmala text; refusing to render an incorrect first ayah")
        if not text: raise ValueError("First ayah text is empty after removing basmala")
    img=ImageOps.fit(Image.open(background).convert("RGB"),(W,H)); img=ImageEnhance.Brightness(img).enhance(.38).convert("RGBA"); d=ImageDraw.Draw(img)
    d.rectangle((30,30,W-30,H-30),outline=GOLD,width=5); d.rectangle((50,50,W-50,H-50),outline=(190,155,55),width=2)
    title_font=ImageFont.truetype(font_path,44,layout_engine=ImageFont.Layout.RAQM)
    title_clean=surah_name.replace("سُورَةُ","").replace("سورة","").strip(); title_text=f"سُورَةُ {title_clean}"
    title_w=d.textlength(title_text,font=title_font,direction="rtl")
    d.ellipse((W//2-title_w/2-48,85,W//2+title_w/2+48,185),outline=GOLD,width=3)
    d.text((W//2,135),title_text,font=title_font,fill=GOLD,anchor="mm",direction="rtl")
    num=str(ayah).translate(DIGITS); text=text+f" ﴿{num}﴾"; layout=None
    for size in range(68,29,-2):
        f=ImageFont.truetype(font_path,size,layout_engine=ImageFont.Layout.RAQM); lines=[]; cur=""
        for word in text.split():
            test=(cur+" "+word).strip(); box=d.textbbox((0,0),test,font=f,direction="rtl")
            if cur and box[2]-box[0]>W-190: lines.append(cur); cur=word
            else: cur=test
        if cur: lines.append(cur)
        step=int(size*1.75)
        if len(lines)*step<=970: layout=(f,lines,step); break
    if layout is None: raise ValueError("Ayah does not fit image")
    f,lines,step=layout; y=265+(970-len(lines)*step)//2
    for line in lines: d.text((W//2,y),line,font=f,fill=WHITE,anchor="mm",direction="rtl",align="center"); y+=step
    logo_font=ImageFont.truetype(font_path,44,layout_engine=ImageFont.Layout.RAQM)
    d.text((W//2,H-100),"المصحف | Almushaf",font=logo_font,fill=(220,195,130),anchor="mm")
    img.convert("RGB").save(image_path,"JPEG",quality=94,optimize=True)
    caption=f"{surah_name}، الآية {num}\n\n📝 التفسير الميسر:\n{tafsir['text']}\n\n#القرآن_الكريم #المصحف"
    nxt=(surah,ayah+1)
    if ayah==verse["surah"]["numberOfAyahs"]: nxt=(surah+1,1) if surah<114 else (1,1)
    return caption,{"surah":nxt[0],"ayah":nxt[1]}

def post_facebook_image(page_id,token,image_path,caption):
    with open(image_path,"rb") as photo: r=requests.post(f"https://graph.facebook.com/v27.0/{page_id}/photos",data={"caption":caption,"published":"true","access_token":token},files={"source":(os.path.basename(image_path),photo,"image/jpeg")},timeout=120)
    r.raise_for_status(); photo_id=r.json().get("id")
    if not photo_id: raise ValueError("Facebook returned no photo ID")
    return photo_id

def post_facebook_ayah(page_id,token,surah,ayah,background,font_path,image_path):
    caption,nxt=render_ayah_image(surah,ayah,background,font_path,image_path)
    return post_facebook_image(page_id,token,image_path,caption),nxt
