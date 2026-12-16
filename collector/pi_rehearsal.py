"""Synthetic Pi-to-Mac encrypted transfer. No live ledger, secrets or provider access."""
import json
import subprocess
import tempfile
from pathlib import Path

import pi_stage
import pi_vault

# Send only the helper and a disposable public certificate. Keep the SSH pipe
# open while the Mac pulls twice. EOF also cleans up after a lost connection.
REMOTE = """
import json, sys, tempfile, os
from pathlib import Path
os.umask(0o077)
with tempfile.TemporaryDirectory(dir=Path.home(), prefix='quantlab-offline-') as folder:
    root = Path(folder)
    script = root/'pi_stage.py'
    script.write_text(json.loads(sys.stdin.readline()))
    cert = root/'cert.pem'
    cert.write_text(json.loads(sys.stdin.readline()))
    spool = root/'stage'
    spool.mkdir(mode=0o700)
    sys.path.insert(0, folder)
    import pi_stage
    pi_stage.preflight(spool)
    pi_stage.stage(spool, 'a'*64, b'quantlab-synthetic-receipt', cert)
    print(json.dumps([str(script), str(spool)]), flush=True)
    sys.stdin.readline()
"""


def rehearse():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        inbox = root/"inbox"
        inbox.mkdir(mode=0o700)
        cert, key = root/"cert", root/"key"
        subprocess.run([pi_stage.OPENSSL, "req", "-x509", "-newkey", "rsa:3072", "-nodes",
                        "-days", "1", "-subj", "/CN=offline", "-keyout", str(key),
                        "-out", str(cert)], check=True, capture_output=True)
        import shlex
        with subprocess.Popen([*pi_stage.SSH, "-c", shlex.quote(REMOTE)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as remote:
            for data in (Path(pi_stage.__file__).read_text(), cert.read_text()):
                print(json.dumps(data), file=remote.stdin, flush=True)
            script, spool = json.loads(remote.stdout.readline())
            first = pi_stage.pull(script, spool, inbox, key, 0)
            again = pi_stage.pull(script, spool, inbox, key, 0)
            remote.stdin.close()
            if remote.wait(timeout=30):
                raise ValueError("Pi rehearsal cleanup failed")
        sealed, = inbox.glob("*.cms")
        if (first != dict(verified=1, copied=1) or again != dict(verified=1, copied=0)
                or pi_stage.read(sealed, key) != b"quantlab-synthetic-receipt"):
            raise ValueError("Rehearsal mismatch")
        proof = pi_vault._rehearse(sealed, root/"scratch")
        return dict(first=first, repeated=again, local_restore=proof["restored"],
                    independent_restore=False, provider_calls=0, ready_for_cutover=False)


if __name__ == "__main__":
    print(json.dumps(rehearse()))
