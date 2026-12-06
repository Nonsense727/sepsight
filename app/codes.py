"""Observation code table: HL7 OBX-3 code -> internal name (the names the model was trained on).

Monitor numerics use ISO/IEEE 11073-10101 (MDC) codes as in IHE PCD-01; vitals entered by
nurses, labs and demographics use LOINC. A real hospital only has to extend this table with the
codes its monitors are configured to send (vendor HL7 conformance statement).
"""
MDC = {
    "147842": "HR",      # MDC_ECG_HEART_RATE
    "149530": "HR",      # MDC_PULS_OXIM_PULS_RATE (pulse from SpO2 probe)
    "150456": "O2Sat",   # MDC_PULS_OXIM_SAT_O2
    "151562": "Resp",    # MDC_RESP_RATE
    "150021": "SBP",     # MDC_PRESS_BLD_NONINV_SYS
    "150022": "DBP",     # MDC_PRESS_BLD_NONINV_DIA
    "150023": "MAP",     # MDC_PRESS_BLD_NONINV_MEAN
}
LOINC = {
    "8867-4": "HR", "2708-6": "O2Sat", "59408-5": "O2Sat", "9279-1": "Resp", "8310-5": "Temp",
    "8480-6": "SBP", "8462-4": "DBP", "8478-0": "MAP",
    "2524-7": "Lactate", "32693-4": "Lactate", "6690-2": "WBC", "2160-0": "Creatinine",
    "777-3": "Platelets", "1975-2": "Bilirubin_total",
    "30525-0": "Age",
}
# what the mock monitor / lab system sends for each internal name: (code, text, system, unit)
SEND = {
    "HR": ("147842", "MDC_ECG_HEART_RATE", "MDC", "264864^MDC_DIM_BEAT_PER_MIN^MDC"),
    "O2Sat": ("150456", "MDC_PULS_OXIM_SAT_O2", "MDC", "262688^MDC_DIM_PERCENT^MDC"),
    "Resp": ("151562", "MDC_RESP_RATE", "MDC", "264928^MDC_DIM_RESP_PER_MIN^MDC"),
    "SBP": ("150021", "MDC_PRESS_BLD_NONINV_SYS", "MDC", "266016^MDC_DIM_MMHG^MDC"),
    "DBP": ("150022", "MDC_PRESS_BLD_NONINV_DIA", "MDC", "266016^MDC_DIM_MMHG^MDC"),
    "MAP": ("150023", "MDC_PRESS_BLD_NONINV_MEAN", "MDC", "266016^MDC_DIM_MMHG^MDC"),
    "Temp": ("8310-5", "Body temperature", "LN", "Cel^degC^UCUM"),
    "Lactate": ("2524-7", "Lactate", "LN", "mmol/L^mmol/L^UCUM"),
    "WBC": ("6690-2", "Leukocytes", "LN", "10*3/uL^10^3/uL^UCUM"),
    "Creatinine": ("2160-0", "Creatinine", "LN", "mg/dL^mg/dL^UCUM"),
    "Platelets": ("777-3", "Platelets", "LN", "10*3/uL^10^3/uL^UCUM"),
    "Bilirubin_total": ("1975-2", "Bilirubin total", "LN", "mg/dL^mg/dL^UCUM"),
    "Age": ("30525-0", "Age", "LN", "a^year^UCUM"),
}
VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]
LABS = ["Lactate", "WBC", "Creatinine", "Platelets", "Bilirubin_total"]


def lookup(code: str, system: str) -> str | None:
    return (MDC if system.upper() in ("MDC", "MDIL") else LOINC).get(code) or MDC.get(code) or LOINC.get(code)
