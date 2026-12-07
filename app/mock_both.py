"""Run several mock monitors in one process (threads), so pandas is loaded once.

The cloud demo instance has 512 MB and 0.1 vCPU; two separate mock processes did not fit.
Each argument is one mock's argument string:
  python -m app.mock_both "--mode icu --patients demo:0:4" "--mode ward --patients demo:4:8 --bed-offset 4"
"""
import shlex
import sys
import threading

from .mock_monitor import main

threads = [threading.Thread(target=main, args=(shlex.split(arg),)) for arg in sys.argv[1:]]
for t in threads:
    t.start()
for t in threads:
    t.join()
