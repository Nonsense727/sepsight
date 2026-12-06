"""List S3 ETags (MD5 for single-part uploads) of PhysioNet 2019 training files.

Usage: python -I scripts/list_etags.py <out_tsv>
"""
import re
import sys
import urllib.parse
import urllib.request

BUCKET = "https://physionet-open.s3.amazonaws.com"
PREFIX = "challenge-2019/1.0.0/training/"


def main(out: str) -> None:
    rows, token = [], None
    while True:
        params = {"list-type": "2", "prefix": PREFIX, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        xml = urllib.request.urlopen(f"{BUCKET}/?{urllib.parse.urlencode(params)}").read().decode()
        for key, etag in re.findall(r"<Key>([^<]+\.psv)</Key>.*?<ETag>&quot;([0-9a-f]+)&quot;</ETag>", xml):
            rows.append(f"{key.removeprefix(PREFIX)}\t{etag}")
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
        if not m:
            break
        token = m.group(1)
    with open(out, "w") as f:
        f.write("\n".join(rows) + "\n")
    print(f"{len(rows)} etags written to {out}")


if __name__ == "__main__":
    main(sys.argv[1])
