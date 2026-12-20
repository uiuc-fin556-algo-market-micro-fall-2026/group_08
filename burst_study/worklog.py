"""Add the command being run to section 7 of WORK_LOG.txt. Never stops the script that calls it."""
import datetime as dt, os, shlex, sys


def note(text=None):
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "WORK_LOG.txt"), "a") as f:
            cmd = "python3 " + " ".join([os.path.basename(sys.argv[0])] + [shlex.quote(x) for x in sys.argv[1:]])
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {text or cmd}\n")
    except OSError: pass
