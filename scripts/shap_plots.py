"""SHAP figures for the final ensemble (LightGBM trial 5 + trial 16), computed on B-dev rows.

SHAP values come from LightGBM's built-in TreeSHAP (pred_contrib=True), in log-odds units;
the ensemble's contribution is the mean of the two models' contributions (an approximation,
since the ensemble averages probabilities).

Figures (PNG, for the report/slides):
  shap_importance.png  - mean |SHAP| for the top 20 features (one hue: magnitude)
  shap_beeswarm.png    - per-row SHAP for the top 15, coloured by feature value (diverging blue-gray-red)
  shap_dependence.png  - SHAP vs value for 4 key features (small multiples)
  shap_patients.png    - top drivers at one alert hour: a detected septic patient and a false alarm

Usage: python -I scripts/shap_plots.py <features_parquet> <out_dir>
"""
import sys
from pathlib import Path

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

MODELS = ["results/model_v1_t5/lgbm_v0.txt", "results/model_v1_t16/lgbm_v0.txt"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
BLUE, RED, MID = "#257de0", "#ec4647", "#efefef"
DIVERGING = LinearSegmentedColormap.from_list("bgr", [BLUE, MID, RED])
NAMES = {"HR": "Зүрхний цохилт", "MAP": "Дундаж даралт", "SBP": "Систолын даралт", "DBP": "Диастолын даралт",
         "Resp": "Амьсгал", "Temp": "Биеийн хэм", "O2Sat": "SpO2", "ShockIndex": "Шокийн индекс",
         "PulsePressure": "Импульсийн даралт", "ICULOS": "ЭМТ-д байсан цаг (ICULOS)",
         "HospAdmTime": "Эмнэлэгт хэвтсэнээс ЭМТ хүртэл", "Age": "Нас", "Gender": "Хүйс", "WBC": "Цагаан эс (WBC)",
         "Lactate": "Лактат", "Creatinine": "Креатинин", "Platelets": "Тромбоцит", "Bilirubin_total": "Билирубин"}
SUF = [("_hours_since", " · хэмжснээс хойш (ц)"), ("_measured", " · хэмжсэн эсэх"), ("_dev_base", " · суурьаас зөрөх"),
       ("_change", " · өөрчлөлт"), ("_mean6", " · 6ц дундаж"), ("_min6", " · 6ц бага"), ("_max6", " · 6ц их"),
       ("_std6", " · 6ц хэлбэлзэл"), ("_count6", " · 6ц хэмжилт"), ("_delta3", " · 3ц өөрчлөлт"), ("_delta6", " · 6ц өөрчлөлт")]


def label(f):
    for s, t in SUF:
        if f.endswith(s):
            b = f[: -len(s)]
            return NAMES.get(b, b) + t
    return NAMES.get(f, f)


def style(ax):
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    for s in ["left", "bottom"]:
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.xaxis.label.set_color(TEXT2)
    ax.yaxis.label.set_color(TEXT2)


def main(feat_path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "figure.facecolor": "white", "axes.facecolor": "white"})
    boosters = [lgb.Booster(model_file=m) for m in MODELS]
    feats = boosters[0].feature_name()
    df = pd.read_parquet(feat_path)
    dev = df[(df.set == "B") & (df.patient_id.str[1:].astype(int) % 2 == 0)].reset_index(drop=True)
    del df
    X = dev[feats].to_numpy(np.float32)
    risk = np.mean([b.predict(X) for b in boosters], 0)
    rng = np.random.default_rng(0)
    idx = rng.choice(len(dev), size=min(40000, len(dev)), replace=False)
    contrib = np.mean([b.predict(X[idx], pred_contrib=True)[:, :-1] for b in boosters], 0)
    imp = pd.Series(np.abs(contrib).mean(0), index=feats).sort_values(ascending=False)
    imp.to_csv(out / "shap_mean_abs.csv", header=["mean_abs_shap"])

    # 1. global importance
    top = imp.head(20)[::-1]
    fig, ax = plt.subplots(figsize=(8, 6.5))
    ax.barh([label(f) for f in top.index], top.values, color=BLUE, height=0.6)
    ax.set_xlabel("SHAP-ийн дундаж абсолют утга (log-odds)")
    ax.set_title("Эрсдэлд хамгийн их нөлөөлсөн 20 шинж (B-dev, 40,000 цаг)", color=TEXT, fontsize=12, loc="left")
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    style(ax)
    fig.tight_layout()
    fig.savefig(out / "shap_importance.png", dpi=160)
    plt.close(fig)

    # 2. beeswarm-style dot plot
    top15 = list(imp.head(15).index)
    fig, ax = plt.subplots(figsize=(8.5, 6.5))
    for i, f in enumerate(reversed(top15)):
        j = feats.index(f)
        s, v = contrib[:, j], X[idx, j]
        ok = ~np.isnan(v)
        pct = np.full(len(v), np.nan)
        pct[ok] = pd.Series(v[ok]).rank(pct=True).to_numpy()
        y = i + rng.uniform(-0.3, 0.3, len(s))
        ax.scatter(s[~ok], y[~ok], s=3, color="#b3b3b3", alpha=0.5, linewidths=0)
        sc = ax.scatter(s[ok], y[ok], s=3, c=pct[ok], cmap=DIVERGING, vmin=0, vmax=1, alpha=0.6, linewidths=0)
    ax.set_yticks(range(len(top15)))
    ax.set_yticklabels([label(f) for f in reversed(top15)])
    ax.axvline(0, color=TEXT2, linewidth=0.8)
    ax.set_xlabel("SHAP утга: эрсдэлд үзүүлэх нөлөө (log-odds), баруун тийш = эрсдэл өсгөнө")
    ax.set_title("Шинж бүрийн нөлөө ба утгын хамаарал", color=TEXT, fontsize=12, loc="left")
    cb = fig.colorbar(sc, ax=ax, pad=0.01, fraction=0.03)
    cb.set_label("Шинжийн утга (хувь): бага → өндөр · саарал = хэмжээгүй", color=TEXT2, fontsize=9)
    cb.ax.tick_params(colors=TEXT2, labelsize=8)
    style(ax)
    fig.tight_layout()
    fig.savefig(out / "shap_beeswarm.png", dpi=160)
    plt.close(fig)

    # 3. dependence small multiples
    keys = [f for f in ["ICULOS", "Temp_max6", "Resp_mean6", "Lactate"] if f in feats]
    fig, axes = plt.subplots(2, 2, figsize=(9, 6.5), sharey=False)
    for ax, f in zip(axes.flat, keys):
        j = feats.index(f)
        v, s = X[idx, j], contrib[:, j]
        ok = ~np.isnan(v)
        lo, hi = np.nanpercentile(v, [0.5, 99.5])
        keep = ok & (v >= lo) & (v <= hi)
        ax.scatter(v[keep], s[keep], s=3, color=BLUE, alpha=0.25, linewidths=0)
        ax.axhline(0, color=TEXT2, linewidth=0.8)
        ax.set_title(label(f), color=TEXT, fontsize=10, loc="left")
        ax.set_ylabel("SHAP (log-odds)")
        ax.grid(color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        style(ax)
    fig.suptitle("Гол шинжүүдийн утга ба эрсдэлд үзүүлэх нөлөө", color=TEXT, fontsize=12, x=0.02, ha="left")
    fig.tight_layout()
    fig.savefig(out / "shap_dependence.png", dpi=160)
    plt.close(fig)

    # 4. two example patients at one alert hour each
    first = dev[dev.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    dev["ts"] = dev.patient_id.map(first)
    thr = 0.1232  # final ensemble "budget" policy threshold (chosen on A)
    hit = dev[(risk >= thr) & dev.ts.notna() & (dev.hour >= dev.ts - 12) & (dev.hour <= dev.ts)]
    fa = dev[(risk >= thr) & dev.ts.isna()]
    picks = [("Сепсистэй өвчтөн: сепсисээс өмнөх дохио", hit.sort_values("hour").drop_duplicates("patient_id").sample(1, random_state=3).index[0]),
             ("Сепсисгүй өвчтөн: худал дохио", fa.drop_duplicates("patient_id").sample(1, random_state=3).index[0])]
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    for ax, (title, r) in zip(axes, picks):
        c = np.mean([b.predict(X[[r]], pred_contrib=True)[0, :-1] for b in boosters], 0)
        o = np.argsort(-np.abs(c))[:10][::-1]
        vals = c[o]
        names = [f"{label(feats[k])} = {X[r, k]:.1f}" if not np.isnan(X[r, k]) else f"{label(feats[k])} = хэмжээгүй" for k in o]
        ax.barh(names, vals, color=[RED if v > 0 else BLUE for v in vals], height=0.6)
        ax.axvline(0, color=TEXT2, linewidth=0.8)
        row = dev.loc[r]
        extra = f", сепсис эхлэхээс {int(row.ts - row.hour)} цагийн өмнө" if not np.isnan(row.ts) else ""
        ax.set_title(f"{title}\nэрсдэл {risk[r]*100:.1f}% · {int(row.hour)}-р цаг{extra}", color=TEXT, fontsize=10, loc="left")
        ax.set_xlabel("SHAP (log-odds)")
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        style(ax)
    fig.text(0.01, 0.01, "Улаан = эрсдэл өсгөсөн · Цэнхэр = эрсдэл бууруулсан · Нэг цагийн тайлбар, хамгийн их нөлөөтэй 10 шинж",
             color=TEXT2, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(out / "shap_patients.png", dpi=160)
    plt.close(fig)
    print("top 10 by mean |SHAP|:\n" + (imp.head(10)).round(4).to_string())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
