"""Starts a throwaway Plumbline for the test tools, so they never write in the owner's journal, chart or replay score."""
import atexit, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path


def start(port):
    d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    p = subprocess.Popen([sys.executable, "-m", "server", "--port", str(port), "--try-copy", str(Path(d.name) / "try.db")], cwd=Path(__file__).resolve().parent.parent,
                         env={**os.environ, "PYTHONUTF8": "1"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(lambda: (p.terminate(), p.wait(10), d.cleanup()))
    url = f"http://localhost:{port}/"
    for _ in range(80):
        if p.poll() is not None:
            sys.exit("The test copy did not start.")
        try:
            urllib.request.urlopen(url + "api/state", timeout=2).read()
            return url
        except OSError:
            time.sleep(0.5)
    sys.exit("The test copy did not answer.")
