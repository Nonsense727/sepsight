#!/usr/bin/env bash
# Gateway + two mock monitors (4 ICU beds over HL7/MLLP, 4 ward beds via nurse entry).
# Every cycle (240 simulated hours) the demo is reset and replayed with the same patients.
SPEED="${SIM_SPEED:-30}"          # wall-clock seconds per simulated hour
python -m app.edge.server --db /tmp/edge.db --http-port "${PORT:-8000}" &
GW=$!
until curl -sf localhost:${PORT:-8000}/api/patients >/dev/null; do sleep 1; done
while kill -0 $GW 2>/dev/null; do
  curl -s -X POST localhost:${PORT:-8000}/api/reset >/dev/null
  P="--http-port ${PORT:-8000} --refill --speed $SPEED --warmup 8 --max-hours 240"
  python -m app.mock_both "--mode icu --patients demo:0:4 --pool-part 0 $P" \
    "--mode ward --patients demo:4:8 --bed-offset 4 --pool-part 1 --skip-prob 0.1 $P"
done
