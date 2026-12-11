# SepSight: сепсисийн эрт сэрэмжлүүлэг (капстоун төсөл)

Амин үзүүлэлтийн цагийн цуваанаас сепсисийн эрсдэлийг эрт тооцож, сувилагчид дохио өгч, яагаад гэдгийг GenAI-гаар тайлбарладаг **шийдвэр гаргахад туслах** систем. Онош тавихгүй, эмчилгээ зааж өгөхгүй.

**Шууд самбар (зөвхөн унших):** https://nonsense727.github.io/sepsight/

## Бүрэлдэхүүн
| Хэсэг | Файл | Тайлбар |
|---|---|---|
| ML загвар | `scripts/`, `results/FINAL_REPORT_mn.md` | LightGBM ×2, Cap48. Сургалтад ороогүй эмнэлэг дээр AUROC 0.805 (95% CI 0.790–0.822). |
| Edge гарц | `app/edge/` | HL7 v2 (IHE PCD-01) MLLP сонсогч, SQLite, шинж → LightGBM + SHAP, NEWS2, дохио, хоцорсон хэмжилт |
| Mock монитор | `app/mock_monitor.py` | B эмнэлгийн өвчтөнүүдийг HL7-оор (ЭМТ) эсвэл сувилагчийн оруулгаар (тасаг) дахин тоглуулна |
| Сувилагчийн самбар | `app/webui/` | React + TypeScript + Tailwind + shadcn/ui. Орны самбар, эрсдэлийн чиг, 6 цагийн таамаг, NEWS2, SHAP, дохио, гараар хэмжилт ба тэмдэглэл оруулах |
| GenAI (RAG) | `app/rag/` | Монгол мэдлэгийн сан, Gemini, кодоор шалгах (тоо, эшлэл, эм/тун/онош, NEWS2 түвшин) |
| Үүл | `supabase/schema.sql`, `app/edge/sync.py` | Нууцалсан цагийн өгөгдлийг Supabase руу sync хийнэ, Realtime самбар |
| Архитектур | `docs/architecture/index.html` | Системийн архитектурын баримт |

## Ажиллуулах
```
python3 -m venv .venv && .venv/bin/pip install pandas pyarrow lightgbm scikit-learn fastapi uvicorn
bash scripts/download_physionet2019.sh && .venv/bin/python scripts/build_parquet.py   # PhysioNet 2019 (CC BY 4.0)
cp app/.env.example app/.env        # GEMINI_API_KEY, SUPABASE_* (сонголттой)
.venv/bin/python -m app.edge.server                  # http://localhost:8000
.venv/bin/python -m app.mock_monitor --mode icu --speed 2
```
Дэлгэрэнгүй: `app/README_mn.md`.

## Өгөгдөл ба хязгаарлалт
- PhysioNet/CinC Challenge 2019 (CC BY 4.0). Демо зөвхөн сургалтад ороогүй B эмнэлгийн өгөгдлийг ашиглана.
- Загвар АНУ-ын ЭМТ-ийн өгөгдөл дээр сурсан. Монголын эмнэлэгт орон нутгийн өгөгдлөөр дахин сургах шаардлагатай.
- Gemini API-ийн нөхцөл эмнэлзүйн практикт ашиглахыг хориглодог. Энэ нь судалгааны прототип.
