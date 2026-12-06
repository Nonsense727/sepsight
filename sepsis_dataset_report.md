# Datasets for Early Sepsis Warning from Vital-Sign Time Series

_Research compiled 2026-12-01. Every figure below comes from the linked source page. Anything not confirmed is marked **unverified**._

---

## 1. Dataset comparison

### Tier 1: Open access, download today

#### A. PhysioNet/CinC Challenge 2019: *Early Prediction of Sepsis from Clinical Data* (recommended primary dataset)
- **Link:** https://physionet.org/content/challenge-2019/1.0.0/
- **Access / license:** Open access under **Creative Commons Attribution 4.0 (CC BY 4.0)**. No credentialing is needed. Attribution is required, so cite Reyna et al., *Crit Care Med* 2020;48(2):210–217 ([PubMed](https://pubmed.ncbi.nlm.nih.gov/31939789/)).
- **Size:** 40,336 ICU patients in two training sets: **Set A = 20,336** and **Set B = 20,000**, from two hospital systems. A third system's data and part of the test data were held back. The full training download is about **42 MB**.
- **Format:** One pipe-delimited `.psv` file per patient. All files share the same header.
- **Time resolution:** **One row per ICU hour.**
- **Columns (40 + label):**
  - **Vitals (8):** `HR, O2Sat, Temp, SBP, MAP, DBP, Resp, EtCO2`
  - **Labs (26):** `BaseExcess, HCO3, FiO2, pH, PaCO2, SaO2, AST, BUN, Alkalinephos, Calcium, Chloride, Creatinine, Bilirubin_direct, Glucose, Lactate, Magnesium, Phosphate, Potassium, Bilirubin_total, TroponinI, Hct, Hgb, PTT, WBC, Fibrinogen, Platelets`
  - **Demographics (6):** `Age, Gender, Unit1, Unit2, HospAdmTime, ICULOS`
- **Label / horizon:**
  - Sepsis follows **Sepsis-3**: a ≥2-point SOFA change plus suspected infection, where suspicion means blood cultures or IV antibiotics were ordered.
  - Onset is `t_sepsis = min(t_suspicion, t_SOFA)`, provided t_SOFA falls within −24 h to +12 h of t_suspicion.
  - **`SepsisLabel` = 1 for t ≥ t_sepsis − 6 h.** The labels are already shifted, so a per-row classifier is learning to predict about 6 hours early.
  - Non-septic patients are labeled 0 at every hour.
- **Official metric (normalized utility):**
  - Alarms between **12 h before and 3 h after** onset earn up to +1.
  - An early alarm on a septic patient costs at most −0.05.
  - A late or missed detection costs up to **−2.0**.
  - A false alarm on a non-septic patient costs −0.05.
  - The scoring code ships with the challenge.
- **Challenges:**
  - **Class imbalance.** Secondary analyses report about **7% of patients** develop sepsis. Counted per hourly row, positives drop to about **2%**. These figures come from papers, not PhysioNet.
  - **Missingness.** Missing values are encoded as `NaN`, meaning nothing was recorded that hour. Published overall missing rates range from about **78% to 95%**, depending on preprocessing. Labs are the sparsest: 26 of 34 time-varying variables are reported as more than 90% missing. Vitals are recorded more densely but irregularly.
  - **Hospital shift.** Models trained on one hospital system degrade on another, so evaluate on Set A → Set B.
- **Fit for the MVP:** ★★★★★. The data is already hourly, already labeled with a 6-hour lead, open, small, and ready to replay.

#### B. eICU Collaborative Research Database Demo
- **Link:** https://physionet.org/content/eicu-crd-demo/ (v2.0.1)
- **Access / license:** Open, under the **Open Data Commons ODbL v1.0**. The ODbL has share-alike obligations if you redistribute derived *databases*.
- **Content:** **2,520 unit stays (1,841 patients) from 186 hospitals**, a subset of the full eICU-CRD. The hospital count was checked against the downloaded `hospital.csv`.
- **Vitals:** The `vitalPeriodic` table holds **5-minute median** values from bedside monitors (1-minute averages, archived as 5-minute medians). Relevant columns are `heartrate, sao2 (actually SpO2), respiration, temperature, systemicsystolic/systemicdiastolic/systemicmean`. Non-invasive BP is in the separate `vitalAperiodic` table. Documentation: [eicu-crd.mit.edu/eicutables/vitalperiodic](https://eicu-crd.mit.edu/eicutables/vitalperiodic).
- **Labels:** **None provided.** You would have to derive sepsis yourself, for example from diagnoses plus SOFA-style criteria.
- **Challenges:** The vitals are unvalidated monitor data, so expect artifacts. The cohort is small, and labels are DIY.
- **Fit:** ★★★☆☆. It is **excellent as a realistic 5-minute replay source** for the live demo, but weak for training.

#### C. MIMIC-IV Clinical Database Demo
- **Link:** https://physionet.org/content/mimic-iv-demo/ (v2.2)
- **Access / license:** Open, under **ODbL v1.0**.
- **Content:** **100 patients**, with the same schema as full MIMIC-IV but no free-text notes. CSV files total about 15.5 MB.
- **Labels:** None. Sepsis-3 cohorts would have to be built with the MIMIC code repository.
- **Fit:** ★★☆☆☆. Use it to learn the MIMIC schema before applying for full access. It is too small to train on.

### Tier 2: Credentialed access (PhysioNet account + CITI "Data or Specimens Only Research" training + DUA)
Approval typically takes days to weeks, which is **risky inside a 3–4 week window**. Start the application in week 1 only if you need external validation.

| Dataset | Link | Size | Vital resolution | Sepsis label? | License |
|---|---|---|---|---|---|
| **MIMIC-IV** v3.1 | https://physionet.org/content/mimiciv/ | 364,627 patients, 94,458 ICU stays (counts as of v3.0), 2008–2022 | Charted vitals (`icu.chartevents`), typically about hourly (**unverified** on the page) | Derived (Sepsis-3 concepts in the MIMIC code repo) | PhysioNet Credentialed Health Data License 1.5.0 |
| **eICU-CRD** v2.0 | https://physionet.org/content/eicu-crd/ | 200k+ unit encounters, 139k+ patients, 208 hospitals, 2014–2015 | 5-min medians (`vitalPeriodic`) | Derived | PhysioNet Credentialed Health Data License 1.5.0 |
| **HiRID** v1.1.1 | https://physionet.org/content/hirid/ | ~34k admissions | **Every 2 minutes** | No sepsis label. It was built for circulatory-failure early warning (Hyland et al., 2020) | PhysioNet Contributor Review Health Data License 1.5.0. Also requires **a research-question request reviewed by the authors** |
| **Synthetic Health Gym sepsis set** | https://physionet.org/content/synthetic-mimic-iii-health-gym/ | 2,164 synthetic sepsis patients (GAN-generated from MIMIC-III) | Vitals + labs + treatments | Sepsis-only cohort, with no negatives | Credentialed, **despite being synthetic** |
| **Clinical Trajectory Flow ICU** | https://physionet.org/content/clinical-trajectory-flow-icu/ | Includes a 3,362-patient sepsis cohort (HR/BP series) derived from eICU/MIMIC-III | Irregular | Cohort-level | Credentialed |

### Tier 3: Application-based (non-PhysioNet)
- **AmsterdamUMCdb v1.0.2.** Access is requested through the Amsterdam Medical Data Science site with a signed access request and end-user license ([GitHub wiki](https://github-wiki-see.page/m/AmsterdamUMC/AmsterdamUMCdb/wiki)). The original paper says the license required the signature of a practicing intensivist; whether that still applies is **unverified**. This is not realistic for this timeline.

### Tooling worth knowing
- **YAIB (Yet Another ICU Benchmark)** ([github.com/rvandewater/YAIB](https://www.github.com/rvandewater/YAIB), ICLR 2024). It provides harmonized pipelines for MIMIC-III/IV, eICU, HiRID, and AmsterdamUMCdb. Its built-in sepsis task is an **hourly binary prediction with a 6-hour window**. It is useful later if you get credentialed data, because it saves weeks of cohort-building.

---

## 2. Recommendations for a 3–4 week MVP

### 2.1 Data choice
**Train and evaluate on PhysioNet 2019 only.** It is the sole dataset that is open, already hourly, and already labeled with an early-warning horizon. Hold out **Set B entirely** as a "different hospital" test set (train on A, test on B), which is a cheap and honest external validation.

### 2.2 Column subset: start with vitals, then add a few labs
| Stage | Columns | Why |
|---|---|---|
| **v0 (week 1–2)** | `HR, O2Sat, Temp, SBP, MAP, DBP, Resp` + `Age, Gender, ICULOS, HospAdmTime` | These match what a bedside monitor or simulator can stream, and they are the densest columns. Drop `EtCO2` (very sparse) and `Unit1/Unit2` (often missing, and site-specific). |
| **v1 (week 3, optional)** | + `Lactate, WBC, Creatinine, Platelets, Bilirubin_total` | These are clinically tied to SOFA and sepsis. Feed them as "last known value + hours since measured", never as dense series. |

Ship v0 as the headline model. Add v1 only if it gives a measurable lift on Set B, and report it as an ablation.

### 2.3 Missing values (do this per patient, causally, with no look-ahead)
1. **Forward-fill** within each patient only. Never back-fill, because that leaks the future.
2. Add **missingness indicators** per variable (`is_measured`) and **time-since-last-measurement**. In ICU data, the fact that a lab was ordered is itself predictive.
3. Fill values still missing (before the first measurement) with **training-set medians**. Compute those medians on the training split only.
4. **Clip physiologic outliers** to plausible ranges, for example HR 20–250 and Temp 30–43 °C, before computing features.

### 2.4 Sliding windows
- **Window:** the last **6 hours** (try 6, 8, and 12 h) of hourly rows, with **stride 1 h**. That gives one prediction per hour, matching the label.
- **Label:** use the row's `SepsisLabel` at the window's last hour. It already encodes the 6-hour lead.
- **Features per vital** (gradient boosting baseline): last value, mean, min, max, std, **slope** (linear-regression trend over the window), delta from patient baseline (first 6 h of stay), and count of measurements. Add derived values: **shock index = HR/SBP**, pulse pressure = SBP−DBP, and qSOFA-like flags (Resp ≥ 22, SBP ≤ 100).
- **Model order:** (1) a rule baseline (qSOFA/SIRS-style), (2) **LightGBM/XGBoost** on window features, which is fast, strong on this dataset, and explainable with SHAP, (3) optionally a GRU/LSTM or temporal CNN on the raw sequence with mask channels. Skip deep models if time is short.
- **Imbalance:** use class weights or `scale_pos_weight`, not row oversampling. Oversampling duplicates correlated hourly rows.
- **Splitting:** **split by patient**, never by row. Rows from the same stay are highly correlated, so a row split inflates scores.
- **Metrics:** AUROC and **AUPRC**, plus the **official utility score**. Most importantly for a warning tool, report **alarms per patient-day** and **median hours of lead time before onset** at the chosen threshold.
- **Alert logic:** the risk score should only *flag*. Add hysteresis, for example alert when the score exceeds the threshold for 2 consecutive hours, to cut alarm fatigue.

### 2.5 Demo stream: yes, pair real data with replay
Use a two-mode simulator behind one interface (`get_next_vitals(patient_id)`):
1. **Replay mode (primary).** Stream held-out **Set B** patients hour by hour, optionally accelerated (1 h = 2 s). The ground-truth `SepsisLabel` is known, so the demo can honestly show "flag raised X hours before onset", including false alarms and misses.
2. **Synthetic/scenario mode (secondary).** Use a small parametric generator. Start from a patient's baseline, inject a deterioration trajectory (rising HR and Resp, falling MAP/SBP, temperature spike or drop) plus Gaussian noise and random dropouts. It is good for controlled "what-if" demos. **Label it clearly as synthetic and never evaluate the model on it.**
3. **Optional realism upgrade.** Use the **eICU-CRD demo `vitalPeriodic`** (open, 5-minute) to show a sub-hourly monitor-style feed, and aggregate it to hourly before scoring. The model was trained on hourly data.

### 2.6 Framing and safety notes
- Present it as **"early-warning risk trend, decision support only"**, not diagnosis or treatment.
- PhysioNet 2019 labels depend on *orders* for cultures and antibiotics, so the model partly learns clinician behavior. State this limitation.
- Under CC BY 4.0, include attribution in the app and the slides.

### 2.7 Suggested 4-week plan
| Week | Deliverable |
|---|---|
| 1 | Load PhysioNet 2019, run EDA (missingness, imbalance), build the causal preprocessing and windowing pipeline, and set the qSOFA baseline. Optionally start the PhysioNet credentialing application. |
| 2 | Train the LightGBM vitals-only model with patient-level CV on Set A, then evaluate on Set B (AUROC, AUPRC, utility, lead time). |
| 3 | Build the replay and synthetic streamer and the scoring service (FastAPI or similar). Run the vitals + labs ablation. |
| 4 | Build the dashboard (trend charts, risk gauge, SHAP top drivers per alert), tune thresholds and hysteresis, and write it up. |

---

## Sources
- PhysioNet Challenge 2019 dataset: https://physionet.org/content/challenge-2019/1.0.0/
- Reyna et al., Crit Care Med 2020: https://pubmed.ncbi.nlm.nih.gov/31939789/
- MIMIC-IV Demo: https://physionet.org/content/mimic-iv-demo/
- MIMIC-IV: https://physionet.org/content/mimiciv/
- eICU-CRD Demo: https://physionet.org/content/eicu-crd-demo/
- eICU-CRD: https://physionet.org/content/eicu-crd/
- eICU vitalPeriodic docs: https://eicu-crd.mit.edu/eicutables/vitalperiodic
- HiRID: https://physionet.org/content/hirid/
- Health Gym synthetic sepsis: https://physionet.org/content/synthetic-mimic-iii-health-gym/
- Clinical Trajectory Flow ICU: https://physionet.org/content/clinical-trajectory-flow-icu/
- AmsterdamUMCdb wiki: https://github-wiki-see.page/m/AmsterdamUMC/AmsterdamUMCdb/wiki
- YAIB: https://www.github.com/rvandewater/YAIB, and the paper at https://arxiv.org/pdf/2306.05109
- Missingness and imbalance figures from secondary literature: https://arxiv.org/pdf/2010.09938, https://arxiv.org/pdf/2106.10352, https://arxiv.org/pdf/2303.12799
