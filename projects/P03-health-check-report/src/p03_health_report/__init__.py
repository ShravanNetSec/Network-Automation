"""P03: device health check and facts report (HTML / Excel / JSON).

collect facts (NAPALM getters / PAN-OS API) → normalise → evaluate thresholds
→ report with OK/WARN/CRIT per check, Nagios-style exit code.
"""

__version__ = "1.0.0"
