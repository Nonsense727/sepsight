#!/usr/bin/env bash
# Download PhysioNet/CinC Challenge 2019 training sets A and B from the public S3 mirror.
# Usage: scripts/download_physionet2019.sh <output_dir>
set -euo pipefail
OUT="${1:?output dir required}"
BUCKET="https://physionet-open.s3.amazonaws.com"
PREFIX="challenge-2019/1.0.0"
mkdir -p "$OUT"
LIST="$OUT/keys.txt"; : > "$LIST"
for SET in training_setA training_setB; do
  mkdir -p "$OUT/$SET"
  TOKEN=""
  while :; do
    URL="$BUCKET/?list-type=2&prefix=$PREFIX/training/$SET/&max-keys=1000"
    [ -n "$TOKEN" ] && URL="$URL&continuation-token=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$TOKEN")"
    XML=$(curl -sf "$URL")
    echo "$XML" | grep -oE '<Key>[^<]+\.psv</Key>' | sed -E 's#</?Key>##g' >> "$LIST"
    TOKEN=$(echo "$XML" | grep -oE '<NextContinuationToken>[^<]+' | sed 's/<NextContinuationToken>//' || true)
    [ -z "$TOKEN" ] && break
  done
done
echo "keys listed: $(wc -l < "$LIST")"
curl -sf "$BUCKET/$PREFIX/SHA256SUMS.txt" -o "$OUT/SHA256SUMS.txt"
curl -sf "$BUCKET/$PREFIX/LICENSE.txt" -o "$OUT/LICENSE.txt"
# Download in parallel; keep the setA/setB folder structure.
sed -E "s#^$PREFIX/training/##" "$LIST" | xargs -P 32 -I{} curl -sf --retry 3 "$BUCKET/$PREFIX/training/{}" -o "$OUT/{}"
echo "downloaded: A=$(ls "$OUT/training_setA" | wc -l) B=$(ls "$OUT/training_setB" | wc -l)"
