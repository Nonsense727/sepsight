"""Shift handover report in ISBAR form (GenAI use #2).

I (identify) and R (recommendation) are written by code: identity is data, and actions must come only from
the hospital's NEWS response table. The LLM writes S (situation), B (background) and A (assessment) from the
shift's numbers, and the same code checks as the alert explanation apply: every number must exist in the
context, no drugs / doses / diagnoses, the NEWS2 level must be copied exactly. If the LLM is unavailable or
its answer fails a check, a deterministic template is used instead.
"""
import json
import re
import time
from datetime import timedelta

from . import explain as ex

SHIFT_H = 12
KIND_MN = {"ml": "ML эрсдэл", "news2": "NEWS2", "overdue": "хоцорсон хэмжилт"}

SYSTEM = """Чи эмнэлгийн сувилагчийн ЭЭЛЖ ХҮЛЭЭЛЦЭХ тайлан бичих туслах. ISBAR хэлбэрийн S, B, A хэсгийг бичнэ.
Дүрэм:
1. Зөвхөн өгсөн КОНТЕКСТ дээр тулгуурла. Тоо, цагийг КОНТЕКСТ-оос яг хуулж бич, өөрөө тооцоолж болохгүй.
2. Онош тавихгүй ("сепсистэй байна" гэж бичихгүй). Эм, тун, эмчилгээ санал болгохгүй. Хийх ажлыг (R) код бичнэ, чи бичихгүй.
3. NEWS2-ын түвшинг КОНТЕКСТ-ийн "NEWS2_одоо.түвшин" талбараас яг хуулж бич.
4. Энгийн, товч монгол хэлээр. Хэсэг бүр 1–3 өгүүлбэр.
5. Гаралт нь ЗӨВХӨН дараах JSON:
{"situation": "S: одоо ямар байна (эрсдэл, NEWS2 ба түвшин, нээлттэй дохио)", "background": "B: энэ ээлжинд юу болсон (эрсдэл, NEWS2-ын өөрчлөлт, гарсан дохио, хэмжилт)", "assessment": "A: аль үзүүлэлт санаа зовоож байна, аль нь тогтвортой, юу дутуу"}"""


def _hm(d):
    return d.strftime("%m/%d %H:%M")


def prepare(gw, pid: str, end):
    """Context of the shift that ends at `end` (gateway clock). Call on the gateway's thread."""
    from ..edge import engine
    p = gw.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
    if p is None:
        raise KeyError("unknown patient")
    first = engine.datetime.fromisoformat(p["first_ts"])
    end_h = engine.hour_of(end, first)
    start_h = end_h - SHIFT_H
    sc = gw.db.execute("SELECT * FROM scores WHERE pid=? AND hour<=? ORDER BY hour", (pid, end_h)).fetchall()
    if not sc:
        raise KeyError("no score yet")
    cur = sc[-1]
    shift = [r for r in sc if r["hour"] > start_h] or [cur]
    at = lambda h: _hm(first + timedelta(hours=h))
    risk = [(r["hour"], r["risk"]) for r in shift]
    news = [(r["hour"], r["news2"]) for r in shift]
    hi_r = max(risk, key=lambda x: x[1])
    hi_n = max(news, key=lambda x: x[1])
    rows = gw.db.execute("SELECT hour, name, value, source FROM obs WHERE pid=? AND hour<=? AND hour>?",
                         (pid, end_h, start_h)).fetchall()
    vit = {}
    for r in rows:
        vit.setdefault(r["name"], []).append((r["hour"], r["value"]))
    vitals = {}
    for k in ex.TREND:
        v = sorted(vit.get(k, []))
        if v:
            vals = [x[1] for x in v]
            vitals[ex.NAMES[k]] = {"эхэнд": ex._r(vals[0]), "одоо": ex._r(vals[-1]),
                                   "хамгийн_бага": ex._r(min(vals)), "хамгийн_их": ex._r(max(vals)), "хэмжилтийн_тоо": len(set(x[0] for x in v))}
    lab_rows = gw.db.execute("SELECT hour, name, value FROM obs WHERE pid=? AND hour<=? AND hour>?", (pid, end_h, end_h - 72)).fetchall()
    labs = {}
    for k in ex.LABS:
        d = sorted((r["hour"], r["value"]) for r in lab_rows if r["name"] == k)
        if d:
            labs[ex.NAMES[k]] = {"сүүлийн": ex._r(d[-1][1], 2), "хэзээ": at(d[-1][0])}
    al = gw.db.execute("SELECT * FROM alerts WHERE pid=? AND hour>? AND hour<=? ORDER BY id", (pid, start_h, end_h)).fetchall()
    alerts = [{"төрөл": KIND_MN.get(a["kind"], a["kind"]), "цаг": at(a["hour"]), "төлөв": "нээлттэй" if a["status"] == "open" else "танилцсан"}
              for a in al]
    open_ml = gw.db.execute("SELECT COUNT(*) FROM alerts WHERE pid=? AND kind='ml' AND status='open'", (pid,)).fetchone()[0]
    nm = json.loads(cur["news_missing"])
    drivers = [ex.label(d["feature"]) for d in json.loads(cur["drivers"]) if d["shap"] > 0][:3]
    age = p["age"]
    ctx = {
        "ор": p["bed"], "тасаг": "энгийн тасаг (2 цаг тутам)" if p["mode"] == "ward" else "ЭМТ (монитор)",
        "насны_бүлэг": f"{int(age // 10 * 10)}–{int(age // 10 * 10 + 9)}" if age is not None else None,
        "хүйс": {1.0: "эр", 0.0: "эм"}.get(p["gender"]),
        "хэвтсэн_цаг": end_h, "ээлж": f"{at(start_h)} – {at(end_h)}",
        "эрсдэл": {"одоо_хувь": ex._r(cur["risk"] * 100), "ээлжийн_эхэнд_хувь": ex._r(risk[0][1] * 100),
                   "хамгийн_их_хувь": ex._r(hi_r[1] * 100), "хамгийн_их_цаг": at(hi_r[0]),
                   "босго_хувь": ex._r(engine.THRESHOLD * 100)},
        "NEWS2_одоо": {"нийт": cur["news2"], "түвшин": ex.LEVEL_MN[cur["level"]],
                       "оноо": {ex.PART_MN.get(k, k): v for k, v in nm["parts"].items()},
                       "дутуу": [ex.PART_MN.get(m, m) for m in nm["missing"]]},
        "NEWS2_ээлжинд": {"эхэнд": news[0][1], "хамгийн_их": hi_n[1], "хамгийн_их_цаг": at(hi_n[0])},
        "эрсдэл_өсгөсөн_шинж": drivers,
        "амин_үзүүлэлт_ээлжинд": vitals, "лаб_72ц": labs,
        "ээлжийн_дохио": alerts, "нээлттэй_ML_дохио": open_ml,
        "_level": cur["level"], "_mode": p["mode"], "_next_due": p["next_due"], "_end": end, "_hour": end_h,
    }
    return ctx


def identify(ctx) -> str:
    sex = f" {ctx['хүйс']}" if ctx["хүйс"] else ""
    age = f", {ctx['насны_бүлэг']} насны{sex}" if ctx["насны_бүлэг"] else ""
    return f"{ctx['ор']}, {ctx['тасаг']}{age}. Хэвтээд {ctx['хэвтсэн_цаг']} цаг. Ээлж: {ctx['ээлж']}."


def recommendation(ctx, kb) -> str:
    """Only actions from the hospital NEWS table and the system's own rules."""
    act = kb.by_id.get("ward-actions")
    out = [ex.monitoring({"_level": ctx["_level"]}, [act] if act else [])]
    if ctx["нээлттэй_ML_дохио"]:
        out.append("Нээлттэй ML дохио байна: эмчлэгч эмчид мэдэгдэж, танилцсан гэж тэмдэглэнэ.")
    if ctx["NEWS2_одоо"]["дутуу"]:
        out.append("Дараагийн хэмжилтэд оруулах: " + ", ".join(ctx["NEWS2_одоо"]["дутуу"]) + ".")
    if ctx["_mode"] == "ward" and ctx["_next_due"]:
        out.append(f"Дараагийн хэмжилт: {ctx['_next_due'][11:16]}.")
    return " ".join(x for x in out if x)


def template(ctx) -> dict:
    r, n, n2 = ctx["эрсдэл"], ctx["NEWS2_одоо"], ctx["NEWS2_ээлжинд"]
    lvl = n["түвшин"] if n["түвшин"] == "эрсдэлгүй" else n["түвшин"] + " эрсдэл"
    s = f"Сепсисийн эрсдэл {r['одоо_хувь']}% (босго {r['босго_хувь']}%), NEWS2 = {n['нийт']} ({lvl})."
    if ctx["нээлттэй_ML_дохио"]:
        s += f" Нээлттэй ML дохио: {ctx['нээлттэй_ML_дохио']}."
    b = (f"Ээлжийн эхэнд эрсдэл {r['ээлжийн_эхэнд_хувь']}%, хамгийн их нь {r['хамгийн_их_хувь']}% ({r['хамгийн_их_цаг']}). "
         f"NEWS2 эхэнд {n2['эхэнд']}, хамгийн их нь {n2['хамгийн_их']} ({n2['хамгийн_их_цаг']}).")
    if ctx["ээлжийн_дохио"]:
        b += " Дохио: " + ", ".join(f"{a['төрөл']} {a['цаг']}" for a in ctx["ээлжийн_дохио"][:4]) + "."
    parts = [f"{k} {v['эхэнд']} → {v['одоо']}" for k, v in list(ctx["амин_үзүүлэлт_ээлжинд"].items())[:4]]
    a = ("Амин үзүүлэлт: " + "; ".join(parts) + ".") if parts else "Энэ ээлжинд амин үзүүлэлт хэмжигдээгүй."
    if ctx["эрсдэл_өсгөсөн_шинж"]:
        a += " Эрсдэл өсгөсөн: " + ", ".join(ctx["эрсдэл_өсгөсөн_шинж"]) + "."
    if n["дутуу"]:
        a += " NEWS2-т дутуу: " + ", ".join(n["дутуу"]) + "."
    return {"situation": s, "background": b, "assessment": a}


def validate(out, ctx, kb) -> list[str]:
    if not isinstance(out, dict) or not all(isinstance(out.get(k), str) and out[k].strip() for k in ("situation", "background", "assessment")):
        return ["JSON бүтэц буруу"]
    text = " ".join(out[k] for k in ("situation", "background", "assessment"))
    problems = []
    act = kb.by_id.get("ward-actions")
    ok = ex.allowed_numbers(ctx, [act] if act else [])
    bad = [x for x in ex._numbers(text) if not any(abs(x - a) <= 0.051 for a in ok)]
    if bad:
        problems.append(f"контекстод байхгүй тоо: {bad[:5]}")
    low = text.lower()
    level = ctx["NEWS2_одоо"]["түвшин"]
    wrong = [w for w in ("эрсдэлгүй", "бага", "дунд", "өндөр") if w != level]
    for sent in re.split(r"(?<=[.!?])\s+", out["situation"].lower()):
        if "news2" in sent and any(re.search(rf"{w}\w*\s+(эрсдэл|түвшин)", sent) or f"({w}" in sent for w in wrong):
            problems.append(f"NEWS2 түвшин буруу (зөв нь: {level})")
            break
    hits = [f for f in ex.FORBIDDEN if re.search(f, low)]
    if hits:
        problems.append("хориотой агуулга (эм/тун/онош)")
    return problems


def generate(ctx, kb, llm=None) -> dict:
    llm = llm or ex.call_llm
    public = {k: v for k, v in ctx.items() if not k.startswith("_")}
    t0 = time.time()
    res = {"source": "template", "problems": []}
    try:
        prompt = "КОНТЕКСТ:\n" + json.dumps(public, ensure_ascii=False, indent=1, default=str)
        provider, raw = llm(SYSTEM, prompt)
        try:
            out = json.loads(raw)
        except json.JSONDecodeError:          # one retry: a model sometimes breaks the JSON
            provider, raw = llm(SYSTEM, prompt)
            out = json.loads(raw)
        problems = validate(out, ctx, kb)
        if problems:
            res.update(problems=problems, rejected_llm=provider, rejected_text=raw[:2000])
            out = template(ctx)
        else:
            res["source"] = provider
            out = {k: re.sub(r"^[SBA]\s*[:：.]\s*", "", out[k].strip()) for k in ("situation", "background", "assessment")}
    except Exception as e:  # no key, network, quota, bad JSON -> deterministic template
        res["problems"] = [f"LLM ашиглагдсангүй: {str(e)[:160]}"]
        out = template(ctx)
    res["latency_ms"] = int((time.time() - t0) * 1000)
    return {**res, "identify": identify(ctx), **out, "recommendation": recommendation(ctx, kb),
            "shift": ctx["ээлж"], "hour": ctx["_hour"]}
