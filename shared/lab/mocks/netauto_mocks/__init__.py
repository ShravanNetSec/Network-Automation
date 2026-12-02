"""FastAPI mock servers that stand in for vendor APIs in the lab.

Each mock follows the real API's URL layout, auth model, envelope format and
error style closely enough that the vendor SDKs and Ansible collections can
be pointed at them. It is not a full emulator. Check every project's
"Validation Status" table to see what was verified against a mock and what
still needs a real platform.

Available mocks: ``panos`` (firewall or Panorama, XML + REST), ``ise`` (ERS +
ANC), ``nsx`` (Policy API), ``servicenow`` (Table API).

Every mock exposes lab-only control endpoints under ``/_mock``:
``GET /_mock/health``, ``POST /_mock/reset``, ``POST /_mock/faults``.
"""

__version__ = "0.1.0"
