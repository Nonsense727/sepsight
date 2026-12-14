"""Minimal HL7 v2.6 (IHE PCD-01 style) messages over MLLP: build, parse, frame, ACK.

Only what the gateway needs: ADT^A01 (admission: bed, sex, admission times, age) and ORU^R01
(numeric observations). Times are HL7 TS (YYYYMMDDHHMMSS, local time, no zone).
"""
from datetime import datetime

from .codes import SEND, lookup

SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"


def ts(dt: datetime) -> str:
    return dt.strftime("%Y%m%d%H%M%S")


def parse_ts(s: str) -> datetime | None:
    s = s.split("^")[0].strip()
    return datetime.strptime(s[:14].ljust(14, "0"), "%Y%m%d%H%M%S") if s else None


def _msh(kind: str, ctrl: str, now: datetime, sender: str) -> str:
    return f"MSH|^~\\&|{sender}|HOSP_B|SEPSIGHT|EDGE|{ts(now)}||{kind}|{ctrl}|P|2.6|||AL|NE"


def _obx(i: int, name: str, value: float, when: datetime) -> str:
    code, text, system, unit = SEND[name]
    return f"OBX|{i}|NM|{code}^{text}^{system}|1.0.0.{i}|{value!r}|{unit}|||||R|||{ts(when)}"


def build_adt(ctrl, pid, bed, sex, unit_admit, hosp_admit, age, now, unit="ICU", sender="MOCK_MONITOR"):
    # EVN-6 = event occurred = unit (ICU / ward) admission; PV1-44 = hospital admission
    seg = [_msh("ADT^A01^ADT_A01", ctrl, now, sender), f"EVN|A01|{ts(now)}||||{ts(unit_admit)}",
           f"PID|||{pid}^^^HOSP_B^PI||^^^^^^U|||{sex}",
           f"PV1||I|{unit}^^{bed}" + "|" * 41 + (ts(hosp_admit) if hosp_admit else "")]
    if age is not None:
        seg.append(_obx(1, "Age", age, now))
    return "\r".join(seg)


def build_discharge(ctrl, pid, bed, when, unit="ICU", sender="MOCK_MONITOR"):
    return "\r".join([_msh("ADT^A03^ADT_A03", ctrl, when, sender), f"EVN|A03|{ts(when)}",
                      f"PID|||{pid}^^^HOSP_B^PI", f"PV1||I|{unit}^^{bed}"])


def build_oru(ctrl, pid, bed, when, values: dict, unit="ICU", sender="MOCK_MONITOR"):
    seg = [_msh("ORU^R01^ORU_R01", ctrl, when, sender), f"PID|||{pid}^^^HOSP_B^PI",
           f"PV1||I|{unit}^^{bed}", f"OBR|1|||182777000^monitoring of patient^SCT|||{ts(when)}"]
    seg += [_obx(i, k, v, when) for i, (k, v) in enumerate(values.items(), 1)]
    return "\r".join(seg)


def parse(msg: str) -> dict:
    """-> {type, ctrl, pid, bed, sex, unit_admit, hosp_admit, when, values{name: float}}"""
    out = {"values": {}}
    for line in msg.replace("\n", "\r").split("\r"):
        f = line.split("|")
        if f[0] == "MSH":
            out["type"], out["ctrl"], out["when"] = f[8].split("^")[0] + "^" + f[8].split("^")[1], f[9], parse_ts(f[6])
        elif f[0] == "EVN" and len(f) > 6:
            out["unit_admit"] = parse_ts(f[6])
        elif f[0] == "PID":
            out["pid"] = f[3].split("^")[0]
            if len(f) > 8 and f[8]:
                out["sex"] = f[8]
        elif f[0] == "PV1":
            loc = f[3].split("^")
            out["unit"], out["bed"] = loc[0], loc[2] if len(loc) > 2 else loc[0]
            if len(f) > 44 and f[44]:
                out["hosp_admit"] = parse_ts(f[44])
        elif f[0] == "OBR" and len(f) > 7 and f[7]:
            out["when"] = parse_ts(f[7])
        elif f[0] == "OBX" and f[2] == "NM":
            code = f[3].split("^")
            name = lookup(code[0], code[2] if len(code) > 2 else "")
            if name and f[5] != "":
                out["values"][name] = float(f[5])
    return out


def frame(msg: str) -> bytes:
    return SB + msg.encode() + EB + CR


def ack(ctrl: str, now: datetime, code="AA") -> str:
    return f"MSH|^~\\&|SEPSIGHT|EDGE|||{ts(now)}||ACK^R01^ACK|A{ctrl}|P|2.6\rMSA|{code}|{ctrl}"
