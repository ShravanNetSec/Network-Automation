// Shapes returned by the portal API (netlab/portal/app.py).

export type Role = "router" | "switch" | "firewall" | "manager" | "host" | "wlc";

export interface Device {
  title: string;
  vendor: string;
  role: Role;
  kind: string;
  ram_mb: number;
  cpus: number;
  uses_kvm: boolean;
  max_ports: number;
  iface_format: string;
  get_image: string;
  console: string[];
  username: string;
}

export interface Catalog {
  devices: Record<string, Device>;
  planned: Record<string, { title: string; reason: string }>;
  reserve_mb: number;
}

export interface JobSummary {
  id: string;
  lab: string;
  action: "deploy" | "destroy";
  done: boolean;
  ok: boolean;
  error: string;
  lines: number;
}

export interface HostInfo {
  free_mb: number | null;
  reserve_mb: number;
  docker_ok: boolean;
  docker_error: string;
  images: Record<string, { image: string; ready: boolean }>;
  running_labs: string[];
  job: JobSummary | null;
}

export interface LabNode {
  device: string;
  position?: { x: number; y: number };
  image?: string;
  mgmt_ip?: string;
  startup_config?: string;
  ip?: string;
  gateway?: string;
}

export interface Lab {
  name: string;
  description?: string;
  mgmt_subnet?: string;
  nodes: Record<string, LabNode>;
  links: [string, string][];
  builtin?: boolean;
}

export interface LabSummary {
  name: string;
  builtin: boolean;
  description?: string;
  nodes?: number;
  ram_mb?: number;
  kvm?: number;
  deployed?: boolean;
  error?: string;
}

export interface PlanResult {
  nodes: { name: string; device: string; mgmt_ip: string; ram_mb: number; image: string }[];
  budget: {
    required_mb: number;
    available_mb: number | null;
    kvm_nodes: number;
    fits: boolean;
    warnings: string[];
  };
  missing_images: { device: string; image: string; how: string }[];
  note: string;
}

export interface NodeState {
  node: string;
  container: string;
  state: string;
  health: string;
  status: string;
  mgmt_ip: string;
}
