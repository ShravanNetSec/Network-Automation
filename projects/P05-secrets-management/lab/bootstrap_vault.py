"""Bootstrap the lab Vault (dev mode) the way you'd set up a real one, at a small scale.

1. A **policy** that only lets the automation read and write ``secret/data/netauto/*``.
2. An **AppRole** (``netauto-automation``) bound to that policy, with short token TTLs.
3. Lab **secrets**: PAN-OS mock credentials and API key, plus NetBox/lab placeholders.
4. The AppRole ``role_id`` / ``secret_id`` written to ``.local/vault-approle.env``
   (gitignored). The root token is only used here and is never stored.

    $env:VAULT_ADDR = "http://127.0.0.1:8200"; $env:VAULT_TOKEN = $env:VAULT_DEV_ROOT_TOKEN
    python projects/P05-secrets-management/lab/bootstrap_vault.py [--panos http://127.0.0.1:8443]
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import httpx
import hvac

ROOT = Path(__file__).resolve().parents[3]
POLICY = """
# netauto automation: read/write its own KV v2 subtree, nothing else
path "secret/data/netauto/*"     { capabilities = ["create", "read", "update"] }
path "secret/metadata/netauto/*" { capabilities = ["read", "list"] }
"""


def panos_keygen(base: str, user: str, password: str) -> str:
    r = httpx.post(
        f"{base}/api/", data={"type": "keygen", "user": user, "password": password}, timeout=10
    )
    m = re.search(r"<key>(.*?)</key>", r.text)
    if not m:
        raise SystemExit(f"keygen failed against {base}: HTTP {r.status_code}")
    return m.group(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panos", default="http://127.0.0.1:8443", help="PAN-OS (mock) base URL")
    args = ap.parse_args()
    client = hvac.Client(
        url=os.environ.get("VAULT_ADDR", "http://127.0.0.1:8200"), token=os.environ["VAULT_TOKEN"]
    )
    if not client.is_authenticated():
        raise SystemExit("VAULT_TOKEN is not valid")

    client.sys.create_or_update_policy("netauto-p05", POLICY)
    if "approle/" not in client.sys.list_auth_methods():
        client.sys.enable_auth_method("approle")
    client.auth.approle.create_or_update_approle(
        "netauto-automation",
        token_policies=["netauto-p05"],
        token_ttl="15m",  # noqa: S106 - a duration, not a password
        token_max_ttl="1h",  # noqa: S106
        secret_id_ttl="24h",  # noqa: S106
    )
    role_id = client.auth.approle.read_role_id("netauto-automation")["data"]["role_id"]
    secret_id = client.auth.approle.generate_secret_id("netauto-automation")["data"]["secret_id"]

    user, pw = os.environ.get("MOCK_USER", "admin"), os.environ.get("MOCK_PASSWORD", "admin")
    key = panos_keygen(args.panos, user, pw)
    kv = client.secrets.kv.v2
    kv.create_or_update_secret(
        "netauto/panos/pa-lab-01", {"username": user, "password": pw, "api_key": key}
    )
    kv.create_or_update_secret("netauto/lab", {"user": "admin", "password": "admin"})

    out = ROOT / ".local" / "vault-approle.env"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"VAULT_ROLE_ID={role_id}\nVAULT_SECRET_ID={secret_id}\n", encoding="utf-8")
    print("policy netauto-p05, approle netauto-automation, secrets under secret/netauto/ created")
    print(f"AppRole credentials written to {out} (gitignored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
