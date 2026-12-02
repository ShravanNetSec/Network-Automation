"""netauto_common: shared building blocks for every project in the library.

Modules
-------
inventory  : load/filter YAML inventories into typed Device models
labguard   : refuse to talk to anything that is not a lab/mock target
logging    : human or JSON structured logging
secrets    : resolve credentials from env / keyring / Ansible-Vault-decrypted files
retry      : exponential backoff with jitter for flaky APIs
diff       : config diffs with change statistics
backup     : timestamped, checksummed config backups with retention
reporting  : render Jinja2 HTML/Markdown reports and JSON artefacts
safety     : ChangeRunner (dry-run default, blast radius, approval gate,
             pre-check -> change -> post-check -> rollback)
exit_codes : the exit codes every CLI in the library uses
"""

__version__ = "0.1.0"
