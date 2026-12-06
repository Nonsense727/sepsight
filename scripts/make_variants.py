"""Remove the ICULOS record-length artifact from a feature file.

Non-septic records in PhysioNet 2019 rarely exceed ~60 h, so "time in ICU" leaks sepsis status.
  noicu : drop ICULOS entirely
  cap48 : ICULOS -> min(ICULOS, 48) and every *_hours_since -> min(value, 48)
          (keeps early-stay information but removes the >60 h signal, including the indirect one
           carried by very long "hours since last measured" values)

Usage: python -I scripts/make_variants.py <in_parquet> <out_noicu_parquet> <out_cap48_parquet>
"""
import sys
import pandas as pd

def main(inp, out_noicu, out_cap):
    df = pd.read_parquet(inp)
    df.drop(columns=["ICULOS"]).to_parquet(out_noicu, index=False)
    hs = [c for c in df.columns if c.endswith("_hours_since")]
    df["ICULOS"] = df["ICULOS"].clip(upper=48)
    df[hs] = df[hs].clip(upper=48)
    df.to_parquet(out_cap, index=False)
    print(f"noicu: {df.shape[1] - 5} features | cap48: {df.shape[1] - 4} features, capped {len(hs)} hours_since columns")

if __name__ == "__main__":
    main(*sys.argv[1:4])
