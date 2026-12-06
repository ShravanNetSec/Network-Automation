// Pure edits on a lab draft. The server re-validates everything on save/plan.
import type { Catalog, Lab, Role } from "./types";

export const NAME_RE = /^[a-z][a-z0-9-]{0,30}$/;

const PREFIX: Record<Role, string> = {
  router: "r",
  switch: "sw",
  firewall: "fw",
  manager: "mgr",
  host: "h",
  wlc: "wlc",
};

export function emptyLab(name = "untitled"): Lab {
  return { name, description: "", mgmt_subnet: "172.30.50.0/24", nodes: {}, links: [] };
}

export function nextNodeName(lab: Lab, role: Role): string {
  const p = PREFIX[role];
  for (let i = 1; ; i++) if (!(`${p}${i}` in lab.nodes)) return `${p}${i}`;
}

export function parseEndpoint(ep: string): { node: string; port: number } {
  const [node, port] = ep.split(":");
  return { node, port: Number((port ?? "").replace(/^eth/, "")) };
}

export function usedPorts(lab: Lab, node: string): Set<number> {
  const used = new Set<number>();
  for (const link of lab.links)
    for (const ep of link) {
      const e = parseEndpoint(ep);
      if (e.node === node) used.add(e.port);
    }
  return used;
}

/** Lowest free ethN on a node, or null when every data port is taken. */
export function freePort(lab: Lab, catalog: Catalog, node: string): number | null {
  const dev = catalog.devices[lab.nodes[node]?.device];
  if (!dev) return null;
  const used = usedPorts(lab, node);
  for (let n = 1; n <= dev.max_ports; n++) if (!used.has(n)) return n;
  return null;
}

export function addLink(lab: Lab, catalog: Catalog, a: string, b: string): Lab | string {
  if (a === b) return "a link needs two different nodes";
  const pa = freePort(lab, catalog, a);
  const pb = freePort(lab, catalog, b);
  if (pa === null) return `${a} has no free data ports`;
  if (pb === null) return `${b} has no free data ports`;
  return { ...lab, links: [...lab.links, [`${a}:eth${pa}`, `${b}:eth${pb}`]] };
}

export function linkId(link: [string, string]): string {
  return `${link[0]}--${link[1]}`;
}

export function removeLink(lab: Lab, id: string): Lab {
  return { ...lab, links: lab.links.filter((l) => linkId(l) !== id) };
}

export function removeNode(lab: Lab, name: string): Lab {
  const nodes = { ...lab.nodes };
  delete nodes[name];
  return {
    ...lab,
    nodes,
    links: lab.links.filter((l) => l.every((ep) => parseEndpoint(ep).node !== name)),
  };
}

export function renameNode(lab: Lab, from: string, to: string): Lab | string {
  if (from === to) return lab;
  if (!NAME_RE.test(to)) return "names: lowercase letters, digits and '-', starting with a letter";
  if (to in lab.nodes) return `${to} already exists`;
  const nodes: Lab["nodes"] = {};
  for (const [k, v] of Object.entries(lab.nodes)) nodes[k === from ? to : k] = v;
  const swap = (ep: string) => {
    const e = parseEndpoint(ep);
    return e.node === from ? `${to}:eth${e.port}` : ep;
  };
  return { ...lab, nodes, links: lab.links.map(([a, b]) => [swap(a), swap(b)]) };
}

export function setLinkPort(
  lab: Lab,
  id: string,
  side: 0 | 1,
  port: number,
  catalog: Catalog,
): Lab | string {
  const idx = lab.links.findIndex((l) => linkId(l) === id);
  if (idx < 0) return "link not found";
  const link = lab.links[idx];
  const { node } = parseEndpoint(link[side]);
  const dev = catalog.devices[lab.nodes[node]?.device];
  if (!dev || port < 1 || port > dev.max_ports)
    return `${node}: ports are eth1..eth${dev?.max_ports ?? 0}`;
  const used = usedPorts(lab, node);
  used.delete(parseEndpoint(link[side]).port);
  if (used.has(port)) return `${node}:eth${port} is already used`;
  const next: [string, string] = [...link] as [string, string];
  next[side] = `${node}:eth${port}`;
  const links = [...lab.links];
  links[idx] = next;
  return { ...lab, links };
}

/** RAM of a draft from the catalog: what the RAM meter shows before a plan. */
export function draftRam(lab: Lab, catalog: Catalog): { mb: number; kvm: number } {
  let mb = 0;
  let kvm = 0;
  for (const n of Object.values(lab.nodes)) {
    const d = catalog.devices[n.device];
    if (!d) continue;
    mb += d.ram_mb;
    if (d.uses_kvm) kvm++;
  }
  return { mb, kvm };
}

export function gb(mb: number | null | undefined): string {
  return mb == null ? "?" : `${(mb / 1024).toFixed(1)} GB`;
}

/** Display name of a port on a device, e.g. SR Linux eth3 -> e1-3. */
export function nativePort(catalog: Catalog, lab: Lab, ep: string): string {
  const e = parseEndpoint(ep);
  const dev = catalog.devices[lab.nodes[e.node]?.device];
  return dev ? dev.iface_format.replace("{n}", String(e.port)) : `eth${e.port}`;
}
