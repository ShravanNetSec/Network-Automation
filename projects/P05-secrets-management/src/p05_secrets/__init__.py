"""P05: secrets and credential management patterns.

* ``vault``: HashiCorp Vault KV v2 provider for ``netauto_common.secrets.get_secret``
  (token or AppRole auth), driven by a name → path/field map.
* ``rotate``: PAN-OS API-key rotation as a ChangeRunner target, with Vault versioning as rollback.
* ``audit``: report-only scan of a repository for secret-handling mistakes.
"""

__version__ = "1.0.0"
