import type {
  Catalog,
  HostInfo,
  JobSummary,
  Lab,
  LabSummary,
  NodeState,
  PlanResult,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body !== undefined) {
    init.body = raw ? (body as string) : JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = raw
      ? "application/x-yaml"
      : "application/json";
  }
  const res = await fetch(path, init);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") msg = data.detail;
      else if (data.detail) msg = JSON.stringify(data.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

export const api = {
  catalog: () => call<Catalog>("GET", "/api/catalog"),
  host: () => call<HostInfo>("GET", "/api/host"),
  labs: () => call<LabSummary[]>("GET", "/api/labs"),
  lab: (name: string) => call<Lab>("GET", `/api/labs/${enc(name)}`),
  save: (lab: Lab) =>
    call<{ saved: string; lab: Lab }>("PUT", `/api/designs/${enc(lab.name)}`, lab),
  remove: (name: string) => call<{ deleted: string }>("DELETE", `/api/designs/${enc(name)}`),
  importYaml: (text: string) => call<Lab>("POST", "/api/import", text, true),
  plan: (lab: Lab) => call<PlanResult>("POST", "/api/plan", lab),
  deploy: (name: string, force = false) =>
    call<JobSummary>("POST", `/api/labs/${enc(name)}/deploy?force=${force}`),
  destroy: (name: string) => call<JobSummary>("POST", `/api/labs/${enc(name)}/destroy`),
  status: (name: string) =>
    call<{ nodes: Record<string, NodeState> }>("GET", `/api/labs/${enc(name)}/status`),
  exportUrl: (name: string, kind: "lab" | "topology" | "ansible" | "nornir") =>
    `/api/labs/${enc(name)}/export/${kind}`,
  consoleUrl: (lab: string, node: string, rows: number, cols: number) => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    return `${proto}://${location.host}/api/console/${enc(lab)}/${enc(node)}?rows=${rows}&cols=${cols}`;
  },
};
