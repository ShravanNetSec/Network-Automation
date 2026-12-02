"""Chapter 4: the PAN-OS XML API lifecycle: keygen -> read -> set -> commit -> poll the job.

This runs against the in-process mock (no network). To target a lab firewall instead,
replace the TestClient with ``httpx.Client(base_url="https://<lab-fw>", verify="lab-ca.pem")``.
The calls are identical.
Run: python docs/00-foundations/examples/ex04_panos_api.py
"""

from __future__ import annotations

import time

import httpx
from defusedxml.ElementTree import fromstring
from fastapi.testclient import TestClient
from netauto_mocks.panos import create_app

VSYS = "/config/devices/entry[@name='localhost.localdomain']/vsys/entry[@name='vsys1']"


class PanXmlApi:
    """A deliberately tiny client, so you can see every call. Use pan-os-python in real projects."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http
        self.key = ""

    def _call(self, **params: str) -> object:
        # POST with form data: keeps the key and the XML out of URLs (and out of proxy logs)
        r = self.http.post("/api/", data=params, headers={"X-PAN-KEY": self.key})
        root = fromstring(r.text)
        if root.get("status") != "success":
            raise RuntimeError(f"PAN-OS error {root.get('code')}: {r.text}")
        return root

    def keygen(self, user: str, password: str) -> None:
        root = self._call(type="keygen", user=user, password=password)
        self.key = root.findtext("result/key")  # type: ignore[attr-defined]

    def op(self, cmd: str) -> object:
        return self._call(type="op", cmd=cmd)

    def set(self, xpath: str, element: str) -> None:
        self._call(type="config", action="set", xpath=xpath, element=element)

    def commit(self, timeout_s: float = 60) -> str:
        root = self._call(type="commit", cmd="<commit></commit>")
        job = root.findtext("result/job")  # type: ignore[attr-defined]
        if job is None:
            return "no changes to commit"  # the idempotent path: nothing was pending
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            j = self.op(f"<show><jobs><id>{job}</id></jobs></show>").find("result/job")  # type: ignore[attr-defined]
            if j.findtext("status") == "FIN":
                return f"job {job}: {j.findtext('result')}"
            time.sleep(0.01)  # a real firewall: poll every 2-5 s
        raise TimeoutError(f"commit job {job} did not finish in {timeout_s}s")


def main() -> str:
    api = PanXmlApi(TestClient(create_app("firewall")))
    api.keygen("admin", "admin")  # lab-only mock credentials
    info = api.op("<show><system><info/></system></show>")
    version = info.findtext("result/system/sw-version")  # type: ignore[attr-defined]
    api.set(
        f"{VSYS}/address", "<entry name='db-01'><ip-netmask>10.10.40.31/32</ip-netmask></entry>"
    )
    first = api.commit()
    second = api.commit()  # nothing changed in the candidate since the last commit
    return f"PAN-OS {version}\nfirst commit: {first}\nsecond commit: {second}"


if __name__ == "__main__":
    print(main())
