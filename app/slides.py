"""Slides ka design: style + text -> HTML -> JPG (1080x1350)."""
import html, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from PIL import Image

W = 1080
APP = Path(__file__).resolve().parent
FONTS = ["Impact", "Inter", "Poppins", "Montserrat", "Space Grotesk", "Oswald", "Anton", "Bebas Neue",
         "Playfair Display", "DM Serif Display", "Lora", "Caveat", "Amiri", "Noto Nastaliq Urdu"]
SINGLE_WEIGHT = {"Impact", "Anton", "Bebas Neue", "DM Serif Display"}
LAYOUTS = ["full", "top", "bottom", "card", "text"]
CHOICES = {
    "layout_cover": LAYOUTS, "layout_body": LAYOUTS, "layout_last": LAYOUTS,
    "align": ["left", "center"], "position": ["top", "middle", "bottom"],
    "case": ["none", "upper"], "highlight": ["color", "marker", "underline", "none"],
    "texture": ["none", "dots", "grid", "frame"], "scenes": ["all", "cover", "none"],
    "heading_font": FONTS, "body_font": FONTS, "urdu_font": ["Noto Nastaliq Urdu", "Amiri"], "ratio": ["4:5", "3:4"],
    "brand_line": ["none", "above", "below", "mixed"],
}
DEFAULT = {
    "bg": "#F4F1EA", "text": "#1C1C1C", "accent": "#C8432B", "muted": "#6B6660",
    "heading_font": "Poppins", "body_font": "Inter", "urdu_font": "Noto Nastaliq Urdu",
    "layout_cover": "full", "layout_body": "top", "layout_last": "text",
    "align": "left", "position": "bottom", "case": "none", "highlight": "color",
    "texture": "none", "scenes": "all", "ratio": "4:5", "brand_line": "none", "heading_size": 84, "inner_heading_size": 72, "body_size": 40, "radius": 28,
    "overlay": 85, "body_words": 28, "edge_text": True, "show_kicker": True, "show_number": True, "show_handle": True, "show_arrow": True,
    "scene_style": "clean editorial photo, soft natural light", "voice": "", "hook_style": "",
    "caption_style": "", "cta_style": "", "hashtags": [], "language": "", "summary": "",
}
RANGES = {"body_words": (6, 40), "heading_size": (52, 170), "inner_heading_size": (40, 150), "body_size": (28, 60), "radius": (0, 80), "overlay": (30, 100)}


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def clean_style(raw, base=None):
    """AI ya user ki di hui style ko mehfooz values mein badalta hai."""
    s = dict(DEFAULT if base is None else {**DEFAULT, **base})
    for k, v in (raw or {}).items():
        if k not in DEFAULT:
            continue
        d = DEFAULT[k]
        if k in ("bg", "text", "accent", "muted"):
            v = str(v).strip()
            if re.fullmatch(r"#[0-9a-fA-F]{3}", v):
                v = "#" + "".join(c * 2 for c in v[1:])
            if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                s[k] = v.upper()
        elif k in CHOICES:
            hit = next((c for c in CHOICES[k] if c.lower() == str(v).strip().lower()), None)
            if hit:
                s[k] = hit
        elif isinstance(d, bool):
            s[k] = v if isinstance(v, bool) else str(v).lower() in ("true", "1", "yes")
        elif k in RANGES:
            try:
                s[k] = max(RANGES[k][0], min(RANGES[k][1], int(float(v))))
            except (TypeError, ValueError):
                pass
        elif isinstance(d, list):
            s[k] = [str(x)[:60] for x in v][:15] if isinstance(v, list) else s[k]
        else:
            s[k] = str(v)[:1200]
    if contrast(s["text"], s["bg"]) < 4.5:
        s["text"] = max(("#111111", "#FFFFFF"), key=lambda c: contrast(c, s["bg"]))
    if contrast(s["muted"], s["bg"]) < 3:
        s["muted"] = s["text"]
    return s


def height(s):
    return 1440 if s.get("ratio") == "3:4" else 1350


def is_rtl(t):
    ar = len(re.findall(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFEFC]", t))
    return ar > len(re.findall(r"[^\W\d_]", t)) / 2 if ar else False


def _rich(t, s):
    t = html.escape(str(t or "").strip())
    t = re.sub(r"\*\*(.+?)\*\*", r"<mark>\1</mark>", t)
    return t.replace("*", "").replace("\n", "<br>")


def has_scene(s, i, n):
    if s["scenes"] == "none" or (s["scenes"] == "cover" and i):
        return False
    return layout_of(s, i, n) != "text"


def layout_of(s, i, n):
    return s["layout_cover" if i == 0 else "layout_last" if i == n - 1 else "layout_body"]


def scene_size(s, i, n):
    return {"full": (1024, 1344 if s.get("ratio") == "3:4" else 1280), "card": (1024, 768)}.get(layout_of(s, i, n), (1024, 768))


def slide_html(s, sl, i, n, handle, scene, logo):
    lay = layout_of(s, i, n)
    if not has_scene(s, i, n) and not scene:
        lay = "text"
    txt = f'{sl.get("heading","")} {sl.get("body","")}'
    rtl = is_rtl(txt)
    pic = ""
    if lay != "text":
        st = f'background-image:url("{Path(scene).resolve().as_uri()}")' if scene else ""
        pic = f'<div class="pic{"" if scene else " empty"}" style=\'{st}\'></div>'
        if lay == "full":
            pic += '<div class="veil"></div>'
    pos = "bottom" if lay in ("top", "card") else "top" if lay == "bottom" else s["position"]
    if lay == "text":
        pos = "middle"
    parts = []
    bl = s["brand_line"]
    if bl != "none":
        nm = f'<img src="{Path(logo).resolve().as_uri()}">' if logo else html.escape(handle)
        line = f'<div class="bl"><i></i>{nm}<i></i></div>'
        if bl == "above" or (bl == "mixed" and i in (0, n - 1)):
            parts.append(line)
            line = ""
    edge = i in (0, n - 1) and not s["edge_text"]
    if sl.get("kicker") and s["show_kicker"] and not edge:
        parts.append(f'<div class="kick">{_rich(sl["kicker"], s)}</div>')
    parts.append(f'<h1>{_rich(sl.get("heading"), s)}</h1>')
    if sl.get("body") and not edge:
        parts.append(f'<p>{_rich(sl["body"], s)}</p>')
    if bl != "none" and line:
        parts.append(line)
    foot = f'<span class="hd">{html.escape(handle)}</span>' if s["show_handle"] and bl == "none" else "<span></span>"
    right = ""
    if s["show_arrow"] and i < n - 1:
        right += '<svg width="54" height="26" viewBox="0 0 54 26"><path d="M0 13h50M39 2l12 11-12 11" fill="none" stroke="currentColor" stroke-width="4"/></svg>'
    if s["show_number"]:
        right = f'<span>{i+1}/{n}</span>' + right
    lg = f'<img class="logo" src="{Path(logo).resolve().as_uri()}">' if logo and bl == "none" else ""
    bare = " bare" if not right and (bl != "none" or not s["show_handle"]) else ""
    return (f'<section class="s {lay} p-{pos} {"cover" if i==0 else "last" if i==n-1 else ""} {"rtl" if rtl else ""} tx-{s["texture"]}{bare}">'
            f'{pic}{lg}<div class="box"><div class="in" dir="{"rtl" if rtl else "ltr"}">{"".join(parts)}</div></div>'
            f'<footer>{foot}<span class="rt">{right}</span></footer></section>')


def css(s):
    H = height(s)
    half = H // 2
    hw = 400 if s["heading_font"] in SINGLE_WEIGHT else 700
    acc = s["accent"]
    acc_txt = acc if contrast(acc, s["bg"]) >= 2.6 else s["text"]
    on_acc = max(("#111111", "#FFFFFF"), key=lambda c: contrast(c, acc))
    mark = {"color": f"color:{acc_txt}", "marker": f"background:{acc};color:{on_acc};padding:0 .14em;border-radius:.08em;box-decoration-break:clone;-webkit-box-decoration-break:clone",
            "underline": f"text-decoration:underline;text-decoration-color:{acc};text-decoration-thickness:.09em;text-underline-offset:.12em", "none": ""}[s["highlight"]]
    o = s["overlay"] / 100
    a = lambda x: f'{s["bg"]}{int(max(0,min(1,x))*255):02X}'
    veil = {"bottom": f"linear-gradient(to top,{a(o)} 0,{a(o*.97)} calc(var(--t,420px)*.72),{a(o*.62)} var(--t,420px),{a(0)} calc(var(--t,420px) + 270px))",
            "top": f"linear-gradient(to bottom,{a(o)} 0,{a(o*.97)} calc(var(--t,420px)*.72),{a(o*.62)} var(--t,420px),{a(0)} calc(var(--t,420px) + 270px))",
            "middle": a(o * .78)}[s["position"]]
    tight = 1.0 if s["heading_font"] in ("Impact", "Anton", "Bebas Neue", "Oswald") else 1.1
    just = {"top": "flex-start", "middle": "center", "bottom": "flex-end"}
    return f"""
*{{box-sizing:border-box;margin:0;padding:0}} body{{width:{W}px;background:{s['bg']}}}
.s{{position:relative;width:{W}px;height:{H}px;overflow:hidden;background:{s['bg']};color:{s['text']};
 font-family:'{s['body_font']}','Inter','{s['urdu_font']}',sans-serif}}
.pic{{position:absolute;background-size:cover;background-position:center}}
.pic.empty{{background:{acc}26}}
.full .pic,.veil{{position:absolute;inset:0}} .veil{{background:{veil}}}
.top .pic{{left:0;right:0;top:0;height:{half}px}} .bottom .pic{{left:0;right:0;bottom:0;height:{half}px}}
.card .pic{{left:72px;right:72px;top:72px;height:{half-60}px;border-radius:{s['radius']}px}}
.box{{position:absolute;left:80px;right:80px;top:90px;bottom:150px;display:flex;flex-direction:column}}
.top .box{{top:{half+50}px}} .card .box{{top:{half+60}px}} .bottom .box{{bottom:{half+50}px}}
.bare .box{{bottom:64px}}
.in{{width:100%;text-align:{s['align']}}} .rtl .in{{text-align:{'center' if s['align']=='center' else 'right'}}}
{''.join(f'.p-{k} .box{{justify-content:{v}}}' for k,v in just.items())}
.top .box,.card .box,.bottom .box{{justify-content:center}}
.kick{{font-size:30px;font-weight:700;color:{acc_txt};margin-bottom:22px}}
h1{{font-family:'{s['heading_font']}','Anton','Montserrat','{s['urdu_font']}',sans-serif;font-weight:{hw};font-size:{s['inner_heading_size']}px;
 line-height:{tight};letter-spacing:{'0' if tight==1.0 else '-.02em'};text-transform:{'uppercase' if s['case']=='upper' else 'none'};text-wrap:balance;overflow-wrap:break-word}}
.cover h1,.last h1{{font-size:{s['heading_size']}px}}
.bl{{display:flex;align-items:center;gap:22px;font-size:25px;font-weight:700;margin:0 0 24px}} .bl:last-child{{margin:26px 0 0}}
.bl i{{flex:1;height:2px;background:currentColor;opacity:.65}} .bl img{{height:46px;max-width:260px;object-fit:contain}}
p{{font-size:{s['body_size']}px;line-height:1.45;margin-top:28px;text-wrap:pretty}}
mark{{background:none;color:inherit;{mark}}}
.rtl h1,.rtl p,.rtl .kick{{font-family:'{s['urdu_font']}','{s['body_font']}',serif;letter-spacing:0;line-height:{2.05 if 'Nast' in s['urdu_font'] else 1.6}}}
.rtl p{{margin-top:12px}}
footer{{position:absolute;left:80px;right:80px;bottom:62px;display:flex;justify-content:space-between;align-items:center;font-size:27px;color:{s['muted']}}}
.full footer{{color:{s['text']}}} .bottom footer{{bottom:0;left:0;right:0;padding:26px 80px;background:{s['bg']}}}
.rt{{display:flex;gap:22px;align-items:center}}
.logo{{position:absolute;right:64px;top:60px;max-width:170px;max-height:110px;object-fit:contain}}
.tx-dots.text{{background-image:radial-gradient({s['muted']}40 3px,transparent 3px);background-size:44px 44px}}
.tx-grid.text{{background-image:linear-gradient({s['muted']}26 2px,transparent 2px),linear-gradient(90deg,{s['muted']}26 2px,transparent 2px);background-size:72px 72px}}
.tx-frame.text:before{{content:'';position:absolute;inset:36px;border:3px solid {acc};border-radius:{s['radius']}px}}
"""


FIT = """<script>
document.fonts.ready.then(()=>{document.querySelectorAll('.box').forEach(b=>{const n=b.firstChild,sec=b.parentElement,
els=[...n.querySelectorAll('h1,p,.kick')];let k=1;const base=els.map(e=>parseFloat(getComputedStyle(e).fontSize));
while((n.scrollHeight>b.clientHeight||n.scrollWidth>b.clientWidth)&&k>.35){k-=.03;els.forEach((e,i)=>e.style.fontSize=base[i]*k+'px')}
const r=sec.getBoundingClientRect(),q=n.getBoundingClientRect();sec.style.setProperty('--t',(sec.classList.contains('p-top')?q.bottom-r.top:r.bottom-q.top)+30+'px')})})
</script>"""


def find_browser():
    env = os.environ.get("CS_BROWSER")
    if env:
        return env
    c = []
    for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        r = os.environ.get(v)
        if r:
            c += [rf"{r}\Microsoft\Edge\Application\msedge.exe", rf"{r}\Google\Chrome\Application\chrome.exe"]
    c += [shutil.which(x) for x in ("msedge", "google-chrome", "chromium", "chrome")]
    return next((x for x in c if x and os.path.exists(x)), None)


def render(style, slides, handle, scenes, out_dir, logo=None, only=None):
    """scenes: har slide ki image ka path ya None. JPG files out_dir mein banti hain."""
    exe = find_browser()
    if not exe:
        raise RuntimeError("Microsoft Edge or Chrome was not found. Please install one of them.")
    H = height(style)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(slides)
    idx = [i for i in (range(n) if only is None else only) if 0 <= i < n]
    for a in range(0, len(idx), 5):
        part = idx[a:a + 5]
        body = "".join(slide_html(style, slides[i], i, n, handle, scenes[i], logo) for i in part)
        tmp = Path(tempfile.mkdtemp(prefix="carousel_"))
        try:
            page, png = tmp / "p.html", tmp / "o.png"
            page.write_text(f'<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{(APP/"fonts"/"fonts.css").as_uri()}">'
                            f'<style>{css(style)}</style></head><body>{body}{FIT}</body></html>', encoding="utf-8")
            # Window thori lambi rakhte hain, kyunke headless mode neeche ka hissa kaat sakta hai.
            cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1", "--no-first-run",
                   "--disable-extensions", "--allow-file-access-from-files", f"--user-data-dir={tmp/'u'}", f"--window-size={W},{H*len(part)+400}",
                   "--virtual-time-budget=6000", f"--screenshot={png}", page.as_uri()]
            if sys.platform != "win32":
                cmd.insert(1, "--no-sandbox")
            kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
            try:
                subprocess.run(cmd, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
            except subprocess.TimeoutExpired:
                pass
            for _ in range(40):  # Edge kabhi file thori der baad likhta hai
                if png.exists() and png.stat().st_size:
                    break
                time.sleep(.25)
            else:
                raise RuntimeError("The slide could not be rendered. Close all Edge windows and try again.")
            for t in range(20):
                try:
                    im = Image.open(png); im.load(); break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("The slide image was incomplete. Please try again.")
            im = im.convert("RGB")
            if im.width < W or im.height < H * len(part):
                raise RuntimeError(f"The slide came out in the wrong size ({im.width}x{im.height}).")
            for k, i in enumerate(part):
                im.crop((0, k * H, W, (k + 1) * H)).save(out_dir / f"slide-{i+1}.jpg", quality=93, subsampling=0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
