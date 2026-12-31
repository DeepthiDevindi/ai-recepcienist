"""First local setup only. Do not rotate keys for an existing volume."""

import secrets
from pathlib import Path

folder = Path(".snapshot")
folder.mkdir(mode=0o700, exist_ok=True)
for name in ("root", "reader", "bridge"):
    with (folder / name).open("x") as f:
        f.write(secrets.token_hex(32))
