"""Free GPU on Kaggle: sends one private script run, waits, and brings the pictures back.
Uses the same official endpoints as Kaggle's own command line tool."""
import base64, json, os, re
import ai
from ai import AIError

BASE = os.environ.get("CS_KAGGLE", "https://api.kaggle.com/v1") + "/"
KERN = "kernels.KernelsApiService/"
SLUG = "carousel-studio-scenes"

SCRIPT = r'''
import subprocess, sys, json, base64, os, time, threading, gc, traceback
JOB = json.loads(base64.b64decode("@@JOB@@"))
OUT = "/kaggle/working"
os.environ["HF_HOME"] = "/tmp/hf"
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers==0.43.0", "transformers", "accelerate", "huggingface_hub", "peft", "safetensors"], check=True)
import torch
from diffusers import ZImagePipeline
REPO, DT = "Tongyi-MAI/Z-Image-Turbo", torch.bfloat16   # float16 gives black pictures with this model
n = torch.cuda.device_count()
assert n, "No GPU. Verify your phone number in Kaggle settings."
t0 = time.time()
say = lambda *a: print(f"[{time.time()-t0:.0f}s]", *a, flush=True)
say("GPUs:", n)
p = ZImagePipeline.from_pretrained(REPO, transformer=None, vae=None, torch_dtype=DT).to("cuda:0")
emb = []
with torch.no_grad():
    for it in JOB["items"]:
        emb.append([[x.cpu() for x in p.encode_prompt(prompt=[t], device="cuda:0", do_classifier_free_guidance=False)[0]] for t in it["prompts"]])
del p; gc.collect(); torch.cuda.empty_cache()
say("prompts ready")
work = [(i, k) for k in range(JOB["count"]) for i in range(len(JOB["items"]))]
lock, done, errs = threading.Lock(), [], []
pipes, slow = [], set()
for g in range(n):
    q = ZImagePipeline.from_pretrained(REPO, text_encoder=None, tokenizer=None, torch_dtype=DT).to(f"cuda:{g}")
    q.vae.enable_tiling()
    q.set_progress_bar_config(disable=True)
    pipes.append(q)
    say("model on GPU", g)

def run(g):
    while True:
        with lock:
            if not work or time.time() - t0 > JOB["budget"]:
                return
            i, k = work.pop(0)
        it = JOB["items"][i]
        try:
            im = pipes[g](prompt=None, prompt_embeds=[x.to(f"cuda:{g}") for x in emb[i][k]], height=it["h"], width=it["w"], num_inference_steps=9,
                          guidance_scale=0.0, generator=torch.Generator(f"cuda:{g}").manual_seed(it["seed"] + k)).images[0]
            f = f"{JOB['id']}_{i:03d}_{k}.jpg"
            im.convert("RGB").save(f"{OUT}/{f}", quality=95)
            with lock:
                done.append(f)
            say(f)
        except Exception as e:
            errs.append(repr(e)[:300])
            traceback.print_exc()
            e = None
            gc.collect(); torch.cuda.empty_cache()
            if "out of memory" in errs[-1].lower() and g not in slow:
                slow.add(g)
                say("low memory mode on GPU", g)
                pipes[g].enable_model_cpu_offload(gpu_id=g)
                with lock:
                    work.append((i, k))
ts = [threading.Thread(target=run, args=(g,)) for g in range(n)]
[t.start() for t in ts]; [t.join() for t in ts]
json.dump({"id": JOB["id"], "done": done, "errors": errs[:5], "seconds": time.time() - t0}, open(f"{OUT}/result.json", "w"))
say("finished", len(done))
if not done:
    raise SystemExit("No picture was made: " + "; ".join(errs[:2]))
'''


def creds(s):
    """Accepts a KGAT_ token or the older kaggle.json content."""
    k, u = s.get("kaggle_key", ""), s.get("kaggle_user", "").strip().lstrip("@")
    m = re.search(r'"username":"([^"]+)","key":"([^"]+)"', k)
    return (m[1], m[2]) if m else (u, k)


def ready(s):
    u, k = creds(s)
    return bool(u and k)


def whoami(s):
    """The real username behind the token, so nobody has to type it."""
    u, k = creds(s)
    if not k.startswith("KGAT"):
        return u
    d = call({**s, "kaggle_user": u or "x"}, "security.OAuthService/IntrospectToken", {"token": k})
    return str(d.get("username") or d.get("userName") or "")


def call(s, name, body, timeout=60):
    u, k = creds(s)
    if not u or not k:
        raise AIError("Add your Kaggle username and API token in Settings.", "key")
    auth = f"Bearer {k}" if k.startswith("KGAT") else "Basic " + base64.b64encode(f"{u}:{k}".encode()).decode()
    try:
        d = json.loads(ai.http(BASE + (name if "/" in name else KERN + name), json.dumps(body).encode(), {"Authorization": auth, "Content-Type": "application/json"}, timeout) or b"{}")
    except AIError as e:
        if e.kind == "key":
            raise AIError("Kaggle rejected the username or token. If they are right, check that your phone number is verified on Kaggle.", "key") from None
        raise
    if isinstance(d.get("code"), int) and d["code"] >= 400:
        raise AIError(f"Kaggle: {d.get('message')}")
    return d


def quota(s):
    """GPU hours left this week, or None if Kaggle does not say."""
    q = call(s, "GetAcceleratorQuotaStatistics", {}).get("gpuQuota") or {}
    f = lambda x: float(str(x or "0").rstrip("s") or 0) / 3600
    return round(f(q.get("totalTimeAllowed")) - f(q.get("timeUsed")), 1) if q.get("totalTimeAllowed") else None


def push(s, job):
    code = SCRIPT.replace("@@JOB@@", base64.b64encode(json.dumps(job).encode()).decode())
    d = call(s, "SaveKernel", {"slug": f"{creds(s)[0]}/{SLUG}", "newTitle": SLUG, "text": code, "language": "python", "kernelType": "script",
                               "isPrivate": True, "enableGpu": True, "enableTpu": False, "enableInternet": True, "sessionTimeoutSeconds": 12600, "machineShape": "NvidiaTeslaT4"})
    if d.get("error"):
        raise AIError(f"Kaggle did not start the job: {d['error']}")
    return d.get("url", "")


def status(s):
    d = call(s, "GetKernelSessionStatus", {"userName": creds(s)[0], "kernelSlug": SLUG})
    return str(d.get("status") or "QUEUED").upper().split(".")[-1], str(d.get("failureMessage") or "")


def outputs(s):
    files, token, log = {}, None, ""
    while True:
        d = call(s, "ListKernelSessionOutput", {"userName": creds(s)[0], "kernelSlug": SLUG, "pageSize": 100, **({"pageToken": token} if token else {})})
        for f in d.get("files") or []:
            files[os.path.basename(f.get("fileName", ""))] = f.get("url")
        log = log or str(d.get("log") or "")
        token = d.get("nextPageToken")
        if not token:
            return files, log

