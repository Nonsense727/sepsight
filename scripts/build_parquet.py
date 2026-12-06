"""Verify PhysioNet 2019 .psv files against S3 ETags (MD5) and merge them into one Parquet file.

PhysioNet's SHA256SUMS.txt for this project only covers top-level files, so the per-file
check uses the MD5 ETags listed by scripts/list_etags.py.

Usage: python -I scripts/build_parquet.py <raw_dir> <etags_tsv> <out_parquet>
"""
import hashlib
import sys
from pathlib import Path

import pandas as pd


def load_checksums(etags: Path) -> dict[str, str]:
    return dict(line.split("\t") for line in etags.read_text().splitlines() if line)


def main(raw: Path, etags: Path, out: Path) -> None:
    sums = load_checksums(etags)
    frames, bad, missing = [], [], 0
    for set_name, tag in (("training_setA", "A"), ("training_setB", "B")):
        files = sorted((raw / set_name).glob("*.psv"))
        for f in files:
            rel = f"{set_name}/{f.name}"
            data = f.read_bytes()
            if sums.get(rel) != hashlib.md5(data).hexdigest():
                bad.append(rel)
                continue
            df = pd.read_csv(f, sep="|")
            df.insert(0, "hour", range(len(df)))
            df.insert(0, "set", tag)
            df.insert(0, "patient_id", f.stem)
            frames.append(df)
        expected = sum(1 for k in sums if k.startswith(set_name + "/"))
        missing += expected - len(files)
        print(f"{set_name}: {len(files)} files read, {expected} expected")
    if bad:
        print(f"checksum mismatches: {len(bad)} (first: {bad[:5]})")
    if missing:
        print(f"files not downloaded: {missing}")
    full = pd.concat(frames, ignore_index=True)
    float_cols = full.select_dtypes("float64").columns
    full[float_cols] = full[float_cols].astype("float32")
    full.to_parquet(out, index=False)
    print(f"wrote {out}: {len(full):,} rows, {full.patient_id.nunique():,} patients, {full.shape[1]} columns")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
