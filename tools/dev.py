"""Runs the server and starts it again whenever a file in app/ changes. tools/local.sh uses it."""
import os
import subprocess
import sys
import time


def stamp():
    return {p: os.stat(p).st_mtime for d, _, files in os.walk("app") for f in files if f.endswith((".py", ".html")) and os.path.exists(p := os.path.join(d, f))}


while True:
    was, server = stamp(), subprocess.Popen([sys.executable, "-m", "app.server"])
    while stamp() == was:
        time.sleep(1)
    print("something changed: starting again", flush=True)
    server.terminate()
    try:
        server.wait(5)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()
