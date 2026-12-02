"""P01: NetBox as the network source of truth.

seed YAML --validate--> SeedModel --plan--> SyncPlan --apply (ChangeRunner)--> NetBox
NetBox --export--> Ansible inventory / netauto inventory / nb_inventory plugin
"""

__version__ = "1.0.0"
