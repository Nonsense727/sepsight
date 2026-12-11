"""GenAI alert explanation (RAG) for nurses, with guardrails in code.

prepare(gw, pid, hour)  -> context dict built from the gateway DB (no name / id leaves: bed, age band)
generate(ctx, kb)       -> retrieve guideline chunks, call the LLM (Gemini -> Groq), validate, or fall
                           back to a deterministic template. Network only; safe to run in a thread.

The LLM never computes anything: all numbers come from the context, and the validator rejects any
answer that contains a number not present in the context or the retrieved chunks, cites a chunk that
was not retrieved, or mentions drugs, doses or a diagnosis.
"""
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        if v.strip().strip('"'):              # an empty placeholder must not hide a later real value
            os.environ.setdefault(k.strip(), v.strip().strip('"'))

NAMES = {"HR": "Зүрхний цохилт", "MAP": "Дундаж даралт", "SBP": "Систолын даралт", "DBP": "Диастолын даралт",
         "Resp": "Амьсгал", "Temp": "Биеийн хэм", "O2Sat": "SpO2", "ShockIndex": "Шокийн индекс",
         "PulsePressure": "Импульсийн даралт", "ICULOS": "Хэвтсэн хугацаа (≤48ц)", "HospAdmTime": "Эмнэлэгт хэвтсэнээс хойш",
         "Age": "Нас", "Gender": "Хүйс", "WBC": "Цагаан эс (WBC)", "Lactate": "Лактат", "Creatinine": "Креатинин",
         "Platelets": "Тромбоцит", "Bilirubin_total": "Билирубин"}
SUF = [("_hours_since", " (хэмжснээс хойших цаг)"), ("_measured", " (энэ цагт хэмжсэн эсэх)"),
       ("_dev_base", " (өөрийн суурь түвшнээс зөрөх)"), ("_change", " (өмнөхөөс өөрчлөлт)"), ("_mean", "ц дундаж"),
       ("_min", "ц хамгийн бага"), ("_max", "ц хамгийн их"), ("_std", "ц хэлбэлзэл"), ("_count", "ц хэмжилтийн тоо"),
       ("_delta", "ц өөрчлөлт")]
LEVEL_MN = {"none": "эрсдэлгүй", "low": "бага", "medium": "дунд", "high": "өндөр"}
PART_MN = {"Resp": "Амьсгал", "O2Sat": "SpO2", "SBP": "Систол", "HR": "Пульс", "Temp": "Хэм", "O2": "Нэмэлт O2", "AVPU": "Ухаан"}
TREND = ["HR", "SBP", "MAP", "Resp", "O2Sat", "Temp"]
LABS = ["Lactate", "WBC", "Creatinine", "Platelets", "Bilirubin_total"]
# "мг" is a dose unit, but "мг/дл" (mg/dL) is a lab unit (creatinine, bilirubin): allowed
FORBIDDEN = [r"\bмг\b(?!\s*/\s*дл)", r"\bmg\b(?!\s*/\s*dl)", r"мкг", r"мл/кг", r"ml/kg", r"антибиотик", r"норадреналин", r"норэпинефрин",
             r"вазопрессор", r"ванкомицин", r"цефтриаксон", r"меропенем", r"пиперациллин", r"гидрокортизон",
             r"дексаметазон", r"парацетамол", r"инсулин", r"дусаа", r"тарь", r"сепсистэй байна", r"сепсис оношил",
             r"онош нь", r"септик шоктой"]


def base_of(feature: str) -> str:
    for s, _ in SUF:
        i = feature.find(s)
        if i > 0:
            return feature[:i]
    return feature


def label(feature: str) -> str:
    for s, t in SUF:
        i = feature.find(s)
        if i > 0:
            b, n = NAMES.get(feature[:i], feature[:i]), feature[i + len(s):]
            return f"{b} ({n}{t})" if t.startswith("ц") else b + t
    return NAMES.get(feature, feature)


def _r(x, nd=1):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def shown_value(feature: str, v):
    """Driver value with its unit, so the LLM cannot read "hours since lactate" as a lactate level."""
    if v is None:
        return "хэмжээгүй"
    if feature.endswith("_hours_since") or "_hours_since" in feature or feature == "ICULOS":
        return f"{v:g} цаг"
    if "_measured" in feature:
        return "энэ цагт хэмжсэн" if v else "энэ цагт хэмжээгүй"
    if "_count" in feature:
        return f"{v:g} удаа"
    if feature == "HospAdmTime":
        return f"тасагт орохоос {abs(v):g} цагийн өмнө"
    if feature == "Gender":
        return "эр" if v == 1 else "эм"
    return v


def prepare(gw, pid: str, hour: int) -> dict:
    """Build the alert context from the gateway's SQLite (call on the gateway's thread)."""
    p = gw.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
    s = gw.db.execute("SELECT * FROM scores WHERE pid=? AND hour=?", (pid, hour)).fetchone()
    if p is None or s is None:
        raise KeyError("no score for this patient-hour")
    news = json.loads(s["news_missing"])
    rows = gw.db.execute("SELECT hour, name, value FROM obs WHERE pid=? AND hour<=? AND hour>?",
                         (pid, hour, hour - 72)).fetchall()
    series = {}
    for r in rows:
        series.setdefault(r["name"], {}).setdefault(r["hour"], []).append(r["value"])
    series = {k: {h: sum(v) / len(v) for h, v in d.items()} for k, d in series.items()}
    trends = {}
    for k in TREND:
        d = {h: v for h, v in series.get(k, {}).items() if h > hour - 24}
        if not d:
            continue
        last_h = max(d)
        prev = [h for h in d if h <= last_h - 4]
        trends[NAMES[k]] = {"сүүлийн": _r(d[last_h]), "хэмжсэнээс хойш_цаг": hour - last_h,
                            "4+ц өмнөх": _r(d[max(prev)]) if prev else None,
                            "24ц хамгийн бага": _r(min(d.values())), "24ц хамгийн их": _r(max(d.values()))}
    labs = {}
    for k in LABS:
        d = series.get(k, {})
        if d:
            hs = sorted(d)
            labs[NAMES[k]] = {"сүүлийн": _r(d[hs[-1]], 2), "хэмжсэнээс хойш_цаг": hour - hs[-1],
                              "өмнөх": _r(d[hs[-2]], 2) if len(hs) > 1 else None}
    drivers = [{"шинж": label(d["feature"]), "код": d["feature"], "утга": shown_value(d["feature"], d["value"]),
                "нөлөө": "эрсдэл өсгөсөн" if d["shap"] > 0 else "эрсдэл бууруулсан"} for d in json.loads(s["drivers"])]
    age = p["age"]
    return {
        "ор": p["bed"], "тасаг": "энгийн тасаг (2 цаг тутам хэмждэг)" if p["mode"] == "ward" else "ЭМТ (монитор)",
        "насны_бүлэг": f"{int(age // 10 * 10)}–{int(age // 10 * 10 + 9)}" if age is not None else None,
        "хүйс": {1.0: "эр", 0.0: "эм"}.get(p["gender"]),
        "эрсдэл_хувь": _r(s["risk"] * 100), "босго_хувь": _r(gw_threshold(gw) * 100),
        "босго_давсан": s["risk"] >= gw_threshold(gw),
        "NEWS2": {"нийт": s["news2"], "түвшин": LEVEL_MN[s["level"]],
                  "оноо": {PART_MN.get(k, k): v for k, v in news["parts"].items()},
                  "дутуу": [PART_MN.get(m, m) for m in news["missing"]]},
        "загварын_шалтгаан_SHAP": drivers, "амин_үзүүлэлт_чиг": trends, "лаб": labs,
        "_level": s["level"], "_pid": pid, "_hour": hour, "_news_parts": news["parts"],
    }


def gw_threshold(gw):
    from ..edge import engine
    return engine.THRESHOLD


SYSTEM = """Чи эмнэлгийн энгийн тасгийн СУВИЛАГЧИД сепсисийн эрт сэрэмжлүүлэг яагаад гарсныг тайлбарлах туслах.
Дүрэм:
1. Зөвхөн өгсөн КОНТЕКСТ болон МЭДЛЭГИЙН ХЭСГҮҮД дээр тулгуурла. Тоог КОНТЕКСТ-оос яг хуулж бич, өөрөө тооцоолж болохгүй.
2. Онош тавихгүй ("сепсистэй байна" гэж бичихгүй). Эм, тун, эмчилгээ санал болгохгүй.
3. NEWS2-ын түвшинг КОНТЕКСТ-ийн "түвшин" талбараас яг хуулж бич. Аль нэг үзүүлэлт дангаараа 3 оноо авсан бол нийт оноо бага байсан ч түвшин "дунд" байдаг. Хяналтын алхмыг код нэмнэ, чи бичихгүй.
4. Энгийн, ойлгомжтой монгол хэлээр, богино бич. Загварын кодын нэр (жишээ нь HR_mean6) бичихгүй.
5. Гаралт нь ЗӨВХӨН дараах JSON:
{"summary": "2–4 өгүүлбэр: эрсдэл хэд, NEWS2 хэд ба түвшин, гол шалтгаан юу", "evidence": [{"feature": "үзүүлэлт", "observation": "өгөгдөлд юу харагдаж байна, яагаад чухал"}], "citations": ["ашигласан хэсгийн id"]}
evidence 2–4 мөр. citations нь доорх хэсгүүдийн id-аас л байна."""


def _query(ctx):
    feats = " ".join(d["шинж"] for d in ctx["загварын_шалтгаан_SHAP"])
    return f"сепсис эрсдэл {feats} NEWS2 {ctx['NEWS2']['түвшин']} хяналт"


def retrieve(ctx, kb, k: int = 6):
    """Hospital action table + the glossary chunk of each top SHAP driver + best text matches."""
    bases = list(dict.fromkeys(base_of(d["код"]) for d in ctx["загварын_шалтгаан_SHAP"]))
    must = ["ward-actions"]
    for b in bases[:3]:
        hit = next((c["id"] for c in kb.chunks if c["id"].startswith("feat-") and b in c["tags"]), None)
        if hit and hit not in must:
            must.append(hit)
    tags = bases + [p for p, v in ctx["_news_parts"].items() if v]
    return kb.retrieve(_query(ctx), tags, k=k, must=must)


def _numbers(text: str) -> list[float]:
    return [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.])\d+(?:[.,]\d+)?", text)]


def allowed_numbers(ctx, chunks) -> set:
    vals = set(range(0, 13)) | {24, 48, 72}
    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            for nd in (0, 1, 2):
                vals.add(round(float(o), nd))
                vals.add(round(abs(float(o)), nd))   # "-1397.2 h" is written as "1397.2 цагийн өмнө"
        elif isinstance(o, str):
            vals.update(_numbers(o))
    walk({k: v for k, v in ctx.items() if not k.startswith("_")})
    for c in chunks:
        vals.update(_numbers(c["text"] + " " + c["title"]))
    return vals


def validate(out, ctx, chunks) -> list[str]:
    problems = []
    if not isinstance(out, dict) or not isinstance(out.get("summary"), str) or not out["summary"].strip():
        return ["JSON бүтэц буруу"]
    ev = out.get("evidence") if isinstance(out.get("evidence"), list) else []
    text = " ".join([out["summary"], str(out.get("monitoring", ""))] +
                    [f"{e.get('feature', '')} {e.get('observation', '')}" for e in ev if isinstance(e, dict)])
    ids = {c["id"] for c in chunks}
    cites = out.get("citations") or []
    if not cites or any(c not in ids for c in cites):
        problems.append("эшлэл буруу эсвэл байхгүй")
    ok = allowed_numbers(ctx, chunks)
    bad = [n for n in _numbers(text) if not any(abs(n - a) <= 0.051 for a in ok)]
    if bad:
        problems.append(f"контекстод байхгүй тоо: {bad[:5]}")
    low = text.lower()
    level = ctx["NEWS2"]["түвшин"]
    wrong = [w for w in ("эрсдэлгүй", "бага", "дунд", "өндөр") if w != level]
    for sent in re.split(r"(?<=[.!?])\s+", low):
        if "news2" in sent and any(re.search(rf"{w}\w*\s+(эрсдэл|түвшин)", sent) or f"({w}" in sent for w in wrong):
            problems.append(f"NEWS2 түвшин буруу (зөв нь: {level})")
            break
    hits = [f for f in FORBIDDEN if re.search(f, low)]
    if hits:
        problems.append("хориотой агуулга (эм/тун/онош): " + ", ".join(h.strip("\\b") for h in hits))
    return problems


def template(ctx, chunks) -> dict:
    up = [d for d in ctx["загварын_шалтгаан_SHAP"] if d["нөлөө"] == "эрсдэл өсгөсөн"][:3]
    n = ctx["NEWS2"]
    s = (f"Загварын тооцоолсон сепсисийн эрсдэл {ctx['эрсдэл_хувь']}% (дохионы босго {ctx['босго_хувь']}%), "
         f"NEWS2 = {n['нийт']} ({n['түвшин'] if n['түвшин'] == 'эрсдэлгүй' else n['түвшин'] + ' эрсдэл'}). ")
    if up:
        s += "Эрсдэлийг хамгийн их өсгөсөн: " + ", ".join(d["шинж"] for d in up) + "."
    ev = []
    for name, t in list(ctx["амин_үзүүлэлт_чиг"].items())[:4]:
        o = f"сүүлийн утга {t['сүүлийн']}"
        if t.get("4+ц өмнөх") is not None:
            o += f", өмнө {t['4+ц өмнөх']}"
        ev.append({"feature": name, "observation": o})
    if n["дутуу"]:
        ev.append({"feature": "NEWS2", "observation": "дутуу: " + ", ".join(n["дутуу"])})
    return {"summary": s, "evidence": ev, "monitoring": monitoring(ctx, chunks), "citations": ["ward-actions", "model-shap"]}


def monitoring(ctx, chunks) -> str:
    """The hospital action-table row for the NEWS2 level, copied verbatim by code (not by the LLM)."""
    act = next((c for c in chunks if c["id"] == "ward-actions"), None)
    key = {"none": "0 оноо", "low": "1–4 оноо", "medium": "дунд эрсдэл", "high": "өндөр эрсдэл"}[ctx["_level"]]
    sent = [x.strip() for x in act["text"].split(". ") if key in x] if act else []
    return (sent[0].rstrip(".") + ".") if sent else ""


def _post(url, body, headers, timeout=40):
    # explicit User-Agent: Cloudflare (in front of Groq) rejects the default Python-urllib one (error 1010)
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "SepSight/1.0", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:   # keep the provider's reason (e.g. quota, location) for the audit log
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            msg = ""
        raise urllib.error.URLError(f"HTTP {e.code} {msg[:160]}".strip()) from None


def call_llm(system: str, user: str) -> tuple[str, str]:
    """-> (provider:model, raw JSON text). Tries Gemini, then Groq."""
    errors = []
    if os.environ.get("GEMINI_API_KEY"):
        # several Gemini models: a busy model (503) or a spent quota (429) moves on to the next;
        # a refused location (400) applies to all of them, so go straight to Groq
        models = os.environ.get("GEMINI_MODELS", os.environ.get("GEMINI_MODEL", "") or
                                "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-flash-lite-latest").split(",")
        for model in [m.strip() for m in models if m.strip()]:
            for attempt in range(2):
                try:
                    r = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              {"systemInstruction": {"parts": [{"text": system}]},
                               "contents": [{"role": "user", "parts": [{"text": user}]}],
                               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}},
                              {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
                    return f"gemini:{model}", r["candidates"][0]["content"]["parts"][0]["text"]
                except (urllib.error.URLError, KeyError, IndexError, TimeoutError) as e:
                    errors.append(f"gemini {model}: {e}")
                    busy = any(c in str(e) for c in ("HTTP 503", "HTTP 500", "timed out"))
                    if busy and attempt == 0:
                        time.sleep(3)               # transient overload: one retry on the same model
                        continue
                    break
            if "HTTP 400" in errors[-1] and "location" in errors[-1].lower():
                break
    if os.environ.get("GROQ_API_KEY"):
        model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
        try:
            r = _post("https://api.groq.com/openai/v1/chat/completions",
                      {"model": model, "temperature": 0.2, "response_format": {"type": "json_object"},
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                      {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
            return f"groq:{model}", r["choices"][0]["message"]["content"]
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError) as e:
            errors.append(f"groq: {e}")
    raise RuntimeError("; ".join(errors) or "LLM түлхүүр тохируулаагүй (app/.env)")


def generate(ctx, kb, llm=call_llm) -> dict:
    chunks = retrieve(ctx, kb)
    public = json.loads(json.dumps({k: v for k, v in ctx.items() if not k.startswith("_")}, ensure_ascii=False))
    for d in public["загварын_шалтгаан_SHAP"]:
        d.pop("код", None)
    user = ("КОНТЕКСТ:\n" + json.dumps(public, ensure_ascii=False, indent=1) + "\n\nМЭДЛЭГИЙН ХЭСГҮҮД:\n" +
            "\n".join(f"[{c['id']}] {c['title']} ({c['source']}): {c['text']}" for c in chunks))
    t0 = time.time()
    result = {"source": "template", "problems": [], "kb_version": kb.version}
    try:
        provider, raw = llm(SYSTEM, user)
        try:
            out = json.loads(raw)
        except json.JSONDecodeError:          # one retry: a model sometimes breaks the JSON
            provider, raw = llm(SYSTEM, user)
            out = json.loads(raw)
        problems = validate(out, ctx, chunks)
        if problems:
            result["problems"] = problems
            result["rejected_llm"] = provider
            result["rejected_text"] = raw[:2000]          # kept for audit / evaluation
            out = template(ctx, chunks)
        else:
            result["source"] = provider
            out["monitoring"] = monitoring(ctx, chunks)
    except Exception as e:  # no key, network, rate limit, bad JSON -> deterministic template
        result["problems"] = [f"LLM ашиглагдсангүй: {str(e)[:160]}"]
        out = template(ctx, chunks)
    result["latency_ms"] = int((time.time() - t0) * 1000)
    out["citations"] = [{"id": c, "title": kb.by_id[c]["title"], "source": kb.by_id[c]["source"]}
                        for c in out.get("citations", []) if c in kb.by_id]
    return {**result, **out}
