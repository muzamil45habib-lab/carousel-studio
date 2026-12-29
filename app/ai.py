"""Gemini / Ollama (text) aur Cloudflare / Pexels (scenes). Sirf Python ki apni library."""
import base64, io, json, os, re, socket, time, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime, timezone
from PIL import Image

GEM = os.environ.get("CS_GEMINI", "https://generativelanguage.googleapis.com/v1beta")
CF = os.environ.get("CS_CF", "https://api.cloudflare.com/client/v4")
PEX = os.environ.get("CS_PEXELS", "https://api.pexels.com/v1")
KLEIN = "@cf/black-forest-labs/flux-2-klein-4b"
KLEIN9 = "@cf/black-forest-labs/flux-2-klein-9b"
SCHNELL = "@cf/black-forest-labs/flux-1-schnell"
UA = {"User-Agent": "CarouselStudio/1.0"}


class AIError(Exception):
    def __init__(self, msg, kind="error"):
        super().__init__(msg)
        self.kind = kind


def http(url, data=None, headers=None, timeout=180):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")[:600]
        e.close()
        kind = {429: "limit", 401: "key", 403: "key", 404: "missing", 503: "busy", 500: "busy"}.get(e.code, "error")
        if "API key not valid" in txt or "API_KEY_INVALID" in txt:
            kind = "key"
        if re.search(r"neurons|daily free allocation|quota", txt, re.I) and e.code != 400:
            kind = "limit"
        raise AIError(f"HTTP {e.code}: {txt}", kind) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if isinstance(e, (TimeoutError, socket.timeout)) or isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout)):
            raise AIError(f"The server did not answer within {timeout} seconds.", "slow") from None
        raise AIError(f"Could not reach the server. Check your internet: {getattr(e,'reason',e)}", "net") from None


# ---------- Text ----------
def gemini_models(key):
    """Is key par mojood Flash models, naya pehle, Lite baad mein."""
    d = json.loads(http(f"{GEM}/models?pageSize=1000", headers={"x-goog-api-key": key}, timeout=30))
    full, lite = [], []
    for m in d.get("models", []):
        name = m.get("name", "").replace("models/", "")
        g = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?(-preview)?", name)
        if g and "generateContent" in m.get("supportedGenerationMethods", []):
            (lite if g[2] else full).append((float(g[1]), not g[3], name))
    names = [x[2] for x in sorted(full, reverse=True)] + [x[2] for x in sorted(lite, reverse=True)]
    if not names:
        raise AIError("No Gemini Flash model is available for this key.", "missing")
    return names


def parse_json(t):
    t = re.sub(r"^```(?:json)?|```$", "", t.strip(), flags=re.M).strip()
    a, b = t.find("{"), t.rfind("}")
    try:
        d = json.loads(t[a:b + 1])
    except ValueError:
        raise AIError("The AI answer came back incomplete. Please try again.", "format") from None
    if not isinstance(d, dict):
        raise AIError("The AI answer came back in the wrong format. Please try again.", "format")
    return d


SLOW = {}   # model -> kab tak isay peeche rakhna hai
SLOWF = None  # main.py file ka path deta hai, taake restart ke baad bhi yaad rahe


def mark_slow(m, sec):
    SLOW[m] = time.time() + sec
    if SLOWF:
        try:
            SLOWF.parent.mkdir(exist_ok=True)
            SLOWF.write_text(json.dumps(SLOW))
        except OSError:
            pass


def _gemini(cfg, system, prompt, images, level="low"):
    key = cfg.get("gemini_key")
    if not key:
        raise AIError("No Gemini API key yet. Paste it in Settings.", "key")
    models = cfg.get("gemini_models") or gemini_models(key)
    cfg["gemini_models"] = models
    if cfg.get("gemini_model") in models:
        models = [cfg["gemini_model"]] + [m for m in models if m != cfg["gemini_model"]]
    now = time.time()
    models = sorted(models, key=lambda m: SLOW.get(m, 0) > now)[:5]
    wait = 80 if len(images) > 10 else 45
    parts = []
    for label, raw in images:
        if label:
            parts.append({"text": label})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(raw).decode()}})
    parts.append({"text": prompt})
    body = lambda low: json.dumps({"system_instruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 1, **({"thinkingConfig": {"thinkingLevel": level}} if low else {})}}).encode()
    last = None
    for m in models:
        low = m.startswith("gemini-3")
        for _ in range(2):
            try:
                d = json.loads(http(f"{GEM}/models/{m}:generateContent", body(low), {"x-goog-api-key": key, "Content-Type": "application/json"}, wait))
                c = (d.get("candidates") or [{}])[0]
                t = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought"))
                if not t:
                    raise AIError("Gemini declined to answer this. Try wording the idea differently.", "blocked")
                return parse_json(t), m
            except AIError as e:
                last = e
                if e.kind in ("key", "net", "blocked"):
                    raise
                if low and "HTTP 400" in str(e):
                    low = False
                    continue
                if e.kind in ("slow", "busy", "limit"):
                    mark_slow(m, 6 * 3600 if e.kind == "slow" else 300)
                if e.kind != "format":
                    break
    if last.kind == "limit":
        raise AIError("The free Gemini limit is used up for now. Try again in a minute. If the daily limit is used up, it will work again tomorrow.", "limit")
    if last.kind in ("slow", "busy"):
        raise AIError("All Gemini models are busy right now. Try again in 2-3 minutes.", "busy")
    raise last


def _ollama(cfg, system, prompt, images):
    m = cfg.get("ollama_model")
    if not m:
        raise AIError("Enter the Ollama model in Settings.", "key")
    body = {"model": m, "stream": False, "format": "json", "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt, **({"images": [base64.b64encode(r).decode() for _, r in images[:8]]} if images else {})}]}
    d = json.loads(http("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}, 900))
    return parse_json(d.get("message", {}).get("content", "")), m


def think(cfg, system, prompt, images=(), level="low"):
    if cfg.get("brain") == "ollama":
        return _ollama(cfg, system, prompt, images)
    try:
        return _gemini(cfg, system, prompt, images, level)
    except AIError as e:
        if e.kind in ("limit", "net", "busy") and cfg.get("ollama_model"):
            return _ollama(cfg, system, prompt, images)
        raise


# ---------- Scenes ----------
def neurons(model, w, h):
    if model == KLEIN9:
        return 1363.64 + 181.82 * max(0, w * h / 1048576 - 1)
    tiles = -(-w // 512) * -(-h // 512)
    return tiles * 26.05 if model == KLEIN else 4 * 4.8 + 4 * 9.6


def utc_day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _to_jpg(raw):
    im = Image.open(io.BytesIO(raw))
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=94)
    return b.getvalue()


def cloudflare(cfg, prompt, w, h, best=False):
    for k in range(2):
        try:
            return _cloudflare(cfg, prompt, w, h, best)
        except AIError as e:
            if k or e.kind not in ("slow", "busy"):
                raise


def _cloudflare(cfg, prompt, w, h, best=False):
    acc, tok = cfg.get("cf_account"), cfg.get("cf_token")
    if not acc or not tok:
        raise AIError("Add your Cloudflare Account ID and token in Settings.", "key")
    model = KLEIN9 if best else SCHNELL if cfg.get("cf_model") == "schnell" else KLEIN
    url = f"{CF}/accounts/{urllib.parse.quote(acc)}/ai/run/{model}"
    head = {"Authorization": f"Bearer {tok}"}
    if model != SCHNELL:
        b = uuid.uuid4().hex
        data = "".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in
                       (("prompt", prompt.replace("\r", " ")), ("width", w), ("height", h), ("seed", uuid.uuid4().int % 2**31))) + f"--{b}--\r\n"
        raw = http(url, data.encode(), {**head, "Content-Type": f"multipart/form-data; boundary={b}"}, 70)
    else:
        w = h = 1024
        raw = http(url, json.dumps({"prompt": prompt[:2000], "steps": 4}).encode(), {**head, "Content-Type": "application/json"}, 70)
    if raw[:1] == b"{":
        d = json.loads(raw)
        img = (d.get("result") or {}).get("image") or d.get("image")
        if not img:
            raise AIError(f"Cloudflare returned no image: {str(d.get('errors'))[:200]}")
        raw = base64.b64decode(img)
    return _to_jpg(raw), neurons(model, w, h)


def pexels(cfg, query, w, h, used=()):
    if not cfg.get("pexels_key"):
        raise AIError("No Pexels key yet.", "key")
    q = urllib.parse.urlencode({"query": query[:90], "per_page": 15, "orientation": "portrait" if h > w else "landscape"})
    d = json.loads(http(f"{PEX}/search?{q}", headers={"Authorization": cfg["pexels_key"]}, timeout=30))
    ph = d.get("photos") or []
    if not ph:
        raise AIError("Pexels has no photo for this scene.", "missing")
    ph = [p for p in ph if p.get("id") not in used][:4]
    if not ph:
        raise AIError("Pexels has no unused photo for this scene.", "missing")
    return [(_to_jpg(http(p["src"]["large2x"], timeout=60)), {"id": p.get("id"), "by": str(p.get("photographer") or "")[:80], "url": str(p.get("url") or "")}) for p in ph]
