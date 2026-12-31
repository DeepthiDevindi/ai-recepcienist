"""Single workstation, single use. No provider secrets in the permit."""

import json
import time
from pathlib import Path

from dotenv import dotenv_values, set_key

permit = Path(".env.session")


def issue(room, identity, now):
    if dotenv_values(".env").get("ENABLE_PAID_API_TESTS") != "true":
        return False
    try:
        with permit.open("x") as f:
            json.dump([room, identity, now], f)
    except FileExistsError:
        return False
    set_key(".env", "ENABLE_PAID_API_TESTS", "false", quote_mode="never")
    return True


def consume(room):
    expected, identity, start = json.loads(permit.read_text())
    if room != expected or not 0 <= time.time() - start < 75:
        raise PermissionError
    permit.unlink()
    return identity, start
