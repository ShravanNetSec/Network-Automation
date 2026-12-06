import { useEffect, useState } from "react";
import { stateOf } from "./DeviceNode";
import { draftRam, gb, nativePort, parseEndpoint } from "./labops";
import type { Catalog, HostInfo, Lab, LabNode, NodeState, PlanResult } from "./types";

export type Selection = { kind: "node"; id: string } | { kind: "edge"; id: string } | null;

interface Props {
  lab: Lab;
  catalog: Catalog;
  host: HostInfo | null;
  selection: Selection;
  plan: PlanResult | null;
  error: string;
  running: boolean;
  states: Record<string, NodeState>;
  onLab: (patch: Partial<Lab>) => void;
  onNode: (name: string, patch: Partial<LabNode>) => void;
  onRename: (from: string, to: string) => void;
  onPort: (edgeId: string, side: 0 | 1, port: number) => void;
  onDelete: () => void;
  onConsole: (node: string) => void;
}

/** A text field that commits on blur or Enter, so typing a name does not rename on every key. */
function Field(props: {
  label: string;
  value: string;
  onCommit: (v: string) => void;
  placeholder?: string;
  disabled?: boolean;
}) {
  const [v, setV] = useState(props.value);
  useEffect(() => {
    setV(props.value);
  }, [props.value]);
  return (
    <label className="field">
      <span>{props.label}</span>
      <input
        value={v}
        placeholder={props.placeholder}
        disabled={props.disabled}
        onChange={(e) => setV(e.target.value)}
        onBlur={() => v !== props.value && props.onCommit(v.trim())}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      />
    </label>
  );
}

function RamMeter({ lab, catalog, host }: { lab: Lab; catalog: Catalog; host: HostInfo | null }) {
  const { mb, kvm } = draftRam(lab, catalog);
  const free = host?.free_mb == null ? null : Math.max(host.free_mb - host.reserve_mb, 0);
  const pct = free ? Math.min(100, (mb / free) * 100) : 0;
  const over = free != null && mb > free;
  return (
    <div className="ram">
      <div className="ram-head">
        <span>RAM</span>
        <span className={over ? "bad" : ""}>
          {gb(mb)} of {gb(free)} free
        </span>
      </div>
      <div className="ram-bar">
        <div className={`ram-fill ${over ? "bad" : pct > 80 ? "warn" : ""}`} style={{ width: `${pct}%` }} />
      </div>
      <div className="ram-note">
        {kvm > 0 && `${kvm} KVM VM${kvm > 1 ? "s" : ""}: 5-15 min to boot. `}
        Free RAM is measured in WSL minus a {gb(host?.reserve_mb ?? 1024)} reserve.
      </div>
    </div>
  );
}

export function Inspector(p: Props) {
  const { lab, catalog, selection } = p;

  if (selection?.kind === "node" && lab.nodes[selection.id]) {
    const name = selection.id;
    const node = lab.nodes[name];
    const dev = catalog.devices[node.device];
    const st = p.states[name];
    const s = stateOf(st, p.running);
    const ports = lab.links
      .flat()
      .filter((ep) => parseEndpoint(ep).node === name)
      .map((ep) => nativePort(catalog, lab, ep));
    return (
      <aside className="inspector">
        <h2>{name}</h2>
        <p className="muted">{dev?.title ?? node.device}</p>
        <Field label="Name" value={name} onCommit={(v) => p.onRename(name, v)} />
        <Field
          label="Image override"
          value={node.image ?? ""}
          placeholder={p.host?.images[node.device]?.image ?? "catalog default"}
          onCommit={(v) => p.onNode(name, { image: v || undefined })}
        />
        <Field
          label="Management IP"
          value={node.mgmt_ip ?? ""}
          placeholder="automatic"
          onCommit={(v) => p.onNode(name, { mgmt_ip: v || undefined })}
        />
        {dev?.kind !== "linux" && (
          <Field
            label="Startup config (path next to the lab file)"
            value={node.startup_config ?? ""}
            placeholder="none"
            onCommit={(v) => p.onNode(name, { startup_config: v || undefined })}
          />
        )}
        {node.device === "linux-host" && (
          <>
            <Field
              label="eth1 address (CIDR)"
              value={node.ip ?? ""}
              placeholder="10.0.1.10/24"
              onCommit={(v) => p.onNode(name, { ip: v || undefined })}
            />
            <Field
              label="Default gateway"
              value={node.gateway ?? ""}
              placeholder="10.0.1.1"
              onCommit={(v) => p.onNode(name, { gateway: v || undefined })}
            />
          </>
        )}
        <dl className="facts">
          <dt>RAM</dt>
          <dd>{gb(dev?.ram_mb)}</dd>
          <dt>Ports in use</dt>
          <dd>{ports.length ? ports.join(", ") : "none"}</dd>
          <dt>Login</dt>
          <dd>{dev?.username}</dd>
          <dt>State</dt>
          <dd>
            <span className={`badge ${s.cls}`}>
              <span className="dot" />
              {st?.status || s.label}
            </span>
          </dd>
          {st?.mgmt_ip && (
            <>
              <dt>Mgmt IP</dt>
              <dd>{st.mgmt_ip}</dd>
            </>
          )}
        </dl>
        <div className="row">
          <button disabled={!p.running || st?.state !== "running"} onClick={() => p.onConsole(name)}>
            Open console
          </button>
          <button className="danger" onClick={p.onDelete}>
            Remove
          </button>
        </div>
      </aside>
    );
  }

  if (selection?.kind === "edge") {
    const link = lab.links.find((l) => `${l[0]}--${l[1]}` === selection.id);
    if (link) {
      return (
        <aside className="inspector">
          <h2>Link</h2>
          {([0, 1] as const).map((side) => {
            const e = parseEndpoint(link[side]);
            const dev = catalog.devices[lab.nodes[e.node]?.device];
            return (
              <label className="field" key={side}>
                <span>
                  {e.node} port ({nativePort(catalog, lab, link[side])})
                </span>
                <select value={e.port} onChange={(ev) => p.onPort(selection.id, side, Number(ev.target.value))}>
                  {Array.from({ length: dev?.max_ports ?? 0 }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>
                      eth{n}
                    </option>
                  ))}
                </select>
              </label>
            );
          })}
          <p className="muted">Lab files always say ethN; netlab maps it to each device's own name.</p>
          <div className="row">
            <button className="danger" onClick={p.onDelete}>
              Remove link
            </button>
          </div>
        </aside>
      );
    }
  }

  const b = p.plan?.budget;
  return (
    <aside className="inspector">
      <h2>Lab</h2>
      <Field label="Name" value={lab.name} onCommit={(v) => p.onLab({ name: v })} />
      <Field label="Description" value={lab.description ?? ""} onCommit={(v) => p.onLab({ description: v })} />
      <Field
        label="Management subnet"
        value={lab.mgmt_subnet ?? ""}
        placeholder="172.30.0.0/24"
        onCommit={(v) => p.onLab({ mgmt_subnet: v || undefined })}
      />
      <RamMeter lab={lab} catalog={catalog} host={p.host} />
      {p.error && <pre className="error">{p.error}</pre>}
      {p.plan && (
        <div className="plan">
          <h3>Plan {b?.fits ? <span className="tag ok">fits</span> : <span className="tag bad">does not fit</span>}</h3>
          {p.plan.note && <p className="muted">{p.plan.note}</p>}
          {b?.warnings.map((w) => (
            <p className="warn-text" key={w}>
              {w}
            </p>
          ))}
          {p.plan.missing_images.length > 0 && (
            <>
              <h3>Images to build first</h3>
              {p.plan.missing_images.map((m) => (
                <div className="missing" key={m.device}>
                  <strong>{m.device}</strong> <code>{m.image}</code>
                  <p>{m.how}</p>
                </div>
              ))}
            </>
          )}
          <table className="plan-table">
            <thead>
              <tr>
                <th>node</th>
                <th>mgmt IP</th>
                <th>RAM</th>
              </tr>
            </thead>
            <tbody>
              {p.plan.nodes.map((n) => (
                <tr key={n.name}>
                  <td>{n.name}</td>
                  <td>{n.mgmt_ip}</td>
                  <td>{gb(n.ram_mb)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small">
        Drag devices in from the left. Drag from a device's dot to another device to cable them.
        Double-click a running device for its console. Delete removes the selection.
      </p>
    </aside>
  );
}
