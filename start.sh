#!/usr/bin/env bash
# Gateway with the built-in patient simulator. It starts with the 8 demo patients (4 ICU, 4 ward);
# visitors can admit more from the dashboard. Autofill keeps at least 3 patients per unit, so the
# public demo never runs empty. SIM_SPEED = wall-clock seconds per simulated hour.
exec python -m app.edge.server --db /tmp/edge.db --http-port "${PORT:-8000}" \
  --sim --sim-demo --sim-autofill "${SIM_AUTOFILL:-3}" --sim-speed "${SIM_SPEED:-30}"
