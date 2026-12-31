"""Generate private local settings once, without printing secrets."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
password = secrets.token_hex(32)
url = f"postgresql+psycopg://receptionist:{password}@127.0.0.1:5433/receptionist"
template = (root / ".env.example").read_text()
with (root / ".env").open("x", encoding="utf8") as env:
    env.write(
        template.replace("POSTGRES_PASSWORD=", "POSTGRES_PASSWORD=" + password).replace(
            "\nDATABASE_URL=", "\nDATABASE_URL=" + url
        )
    )
