import {
  Background,
  ConnectionMode,
  Controls,
  MiniMap,
  ReactFlow,
  useReactFlow,
  type Connection,
  type EdgeChange,
  type NodeChange,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { ConsoleTerm } from "./ConsoleTerm";
import { DeviceNode, type DeviceFlowNode } from "./DeviceNode";
import { Inspector, type Selection } from "./Inspector";
import {
  addLink,
  emptyLab,
  linkId,
  NAME_RE,
  nativePort,
  nextNodeName,
  parseEndpoint,
  removeLink,
  removeNode,
  renameNode,
  setLinkPort,
} from "./labops";
import { LinkEdge, type LinkFlowEdge } from "./LinkEdge";
import { DRAG_TYPE, Palette } from "./Palette";
import type { Catalog, HostInfo, JobSummary, Lab, LabNode, LabSummary, NodeState, PlanResult } from "./types";

const nodeTypes = { device: DeviceNode };
const edgeTypes = { link: LinkEdge };

function withLayout(lab: Lab): Lab {
  const nodes: Lab["nodes"] = {};
  Object.entries(lab.nodes).forEach(([name, n], i) => {
    nodes[name] = n.position ? n : { ...n, position: { x: 60 + (i % 4) * 230, y: 60 + Math.floor(i / 4) * 180 } };
  });
  return { ...lab, nodes };
}

function message(e: unknown): string {
  return e instanceof ApiError || e instanceof Error ? e.message : String(e);
}

type Drawer = { open: boolean; tab: string }; // tab: "log" or a node name

export default function App({ catalog }: { catalog: Catalog }) {
  const flow = useReactFlow();
  const [host, setHost] = useState<HostInfo | null>(null);
  const [labs, setLabs] = useState<LabSummary[]>([]);
  const [lab, setLab] = useState<Lab>(emptyLab());
  const [savedName, setSavedName] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [measured, setMeasured] = useState<Record<string, { width: number; height: number }>>({});
  const [plan, setPlan] = useState<PlanResult | null>(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [states, setStates] = useState<Record<string, NodeState>>({});
  const [job, setJob] = useState<JobSummary | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [drawer, setDrawer] = useState<Drawer>({ open: false, tab: "log" });
  const [consoles, setConsoles] = useState<string[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const logEnd = useRef<HTMLDivElement>(null);

  const builtin = !!lab.builtin && savedName === lab.name;
  const running = !!savedName && savedName === lab.name && !!host?.running_labs.includes(lab.name);
  const busy = !!job && !job.done;

  const flash = (text: string) => {
    setToast(text);
    window.setTimeout(() => setToast(""), 4000);
  };

  // ------------------------------------------------------------------ data loading
  const refreshHost = useCallback(() => api.host().then(setHost).catch(() => setHost(null)), []);
  const refreshLabs = useCallback(() => api.labs().then(setLabs).catch((e) => setError(message(e))), []);

  useEffect(() => {
    refreshHost();
    refreshLabs();
    const t = window.setInterval(refreshHost, 10_000);
    return () => window.clearInterval(t);
  }, [refreshHost, refreshLabs]);

  const refreshStatus = useCallback(() => {
    if (!savedName) return;
    api
      .status(savedName)
      .then((r) => setStates(r.nodes))
      .catch(() => setStates({}));
  }, [savedName]);

  useEffect(() => {
    if (!running && !busy) return;
    refreshStatus();
    const t = window.setInterval(refreshStatus, 5_000);
    return () => window.clearInterval(t);
  }, [running, busy, refreshStatus]);

  useEffect(() => {
    logEnd.current?.scrollIntoView({ block: "end" }); // may return a Promise: never return it
  }, [log]);

  // a job started before this page loaded (or in another tab): follow it
  useEffect(() => {
    if (host?.job && !job) follow(host.job);
  }, [host?.job?.id]); // only when a new job appears

  const edit = (next: Lab) => {
    setLab(next);
    setDirty(true);
    setPlan(null);
  };

  const confirmDiscard = () => !dirty || window.confirm("Discard unsaved changes to this lab?");

  const openLab = async (name: string) => {
    if (!confirmDiscard()) return;
    try {
      const l = await api.lab(name);
      setLab(withLayout(l));
      setSavedName(l.name);
      setDirty(false);
      setSelection(null);
      setPlan(null);
      setError("");
      setStates({});
      setConsoles([]);
      setDrawer((d) => ({ ...d, tab: "log" }));
      window.setTimeout(() => flow.fitView({ padding: 0.2, maxZoom: 1 }), 50);
    } catch (e) {
      setError(message(e));
    }
  };

  const newLab = () => {
    if (!confirmDiscard()) return;
    setLab(emptyLab());
    setSavedName(null);
    setDirty(false);
    setSelection(null);
    setPlan(null);
    setError("");
    setStates({});
    setConsoles([]);
    setDrawer((d) => ({ ...d, tab: "log" }));
  };

  // ------------------------------------------------------------------ save / plan / run
  const save = async (asNew = false): Promise<string | null> => {
    let name = lab.name;
    if (asNew || builtin || name === "untitled" || !NAME_RE.test(name)) {
      const suggestion = builtin || asNew ? `${lab.name}-copy` : lab.name === "untitled" ? "my-lab" : lab.name;
      const answer = window.prompt("Save lab as (lowercase letters, digits, '-'):", suggestion);
      if (!answer) return null;
      name = answer.trim();
      if (!NAME_RE.test(name)) {
        setError("lab name: lowercase letters, digits and '-', max 31 chars, starting with a letter");
        return null;
      }
      if (labs.some((l) => l.name === name && (l.builtin || name !== savedName))) {
        if (labs.some((l) => l.name === name && l.builtin)) {
          setError(`${name} is a built-in profile name; pick another`);
          return null;
        }
        if (!window.confirm(`A lab named ${name} exists. Overwrite it?`)) return null;
      }
    }
    try {
      const res = await api.save({ ...lab, name, builtin: undefined });
      setLab(withLayout({ ...res.lab, builtin: false }));
      setSavedName(name);
      setDirty(false);
      setError("");
      flash(`saved ${res.saved}`);
      refreshLabs();
      return name;
    } catch (e) {
      setError(message(e));
      return null;
    }
  };

  const runPlan = async () => {
    try {
      setPlan(await api.plan({ ...lab, builtin: undefined }));
      setError("");
      setSelection(null);
    } catch (e) {
      setPlan(null);
      setError(message(e));
    }
  };

  const follow = (j: JobSummary) => {
    setJob(j);
    setLog([]);
    setDrawer({ open: true, tab: "log" });
    const es = new EventSource(`/api/jobs/${j.id}/events`);
    es.onmessage = (e) => setLog((l) => [...l, JSON.parse(e.data) as string]);
    es.addEventListener("done", (e) => {
      es.close();
      const done = JSON.parse((e as MessageEvent).data) as JobSummary;
      setJob(done);
      flash(done.ok ? `${done.action} of ${done.lab} finished` : `${done.action} failed: ${done.error}`);
      refreshHost();
      refreshLabs();
      refreshStatus();
    });
    es.onerror = () => {
      // the browser retries on its own; once the job is over there is nothing to resume
      if (es.readyState === EventSource.CLOSED) setJob((cur) => (cur ? { ...cur } : cur));
    };
  };

  const deploy = async () => {
    let name = savedName;
    if (dirty || !savedName || savedName !== lab.name) {
      name = await save();
      if (!name) return;
    }
    if (!name) return;
    try {
      follow(await api.deploy(name));
    } catch (e) {
      const msg = message(e);
      if (e instanceof ApiError && e.status === 409 && msg.startsWith("not enough RAM")) {
        if (window.confirm(`${msg}.\n\nDeploy anyway? Devices may fail to boot or WSL may run out of memory.`)) {
          try {
            follow(await api.deploy(name, true));
          } catch (e2) {
            setError(message(e2));
          }
        }
        return;
      }
      setError(msg);
    }
  };

  const destroy = async () => {
    if (!savedName) return;
    if (!window.confirm(`Destroy lab ${savedName}? Every node in it stops and its runtime state is deleted.`)) return;
    try {
      setConsoles([]);
      follow(await api.destroy(savedName));
    } catch (e) {
      setError(message(e));
    }
  };

  const deleteDesign = async () => {
    if (!savedName || builtin) return;
    if (!window.confirm(`Delete the saved lab file ${savedName}.yml? This cannot be undone.`)) return;
    try {
      await api.remove(savedName);
      setDirty(false);
      refreshLabs();
      setLab(emptyLab());
      setSavedName(null);
    } catch (e) {
      setError(message(e));
    }
  };

  const importFile = async (file: File) => {
    if (!confirmDiscard()) return;
    try {
      const l = await api.importYaml(await file.text());
      setLab(withLayout(l));
      setSavedName(null);
      setDirty(true);
      setError("");
      setPlan(null);
      window.setTimeout(() => flow.fitView({ padding: 0.2, maxZoom: 1 }), 50);
      flash(`imported ${l.name}: save it to deploy`);
    } catch (e) {
      setError(message(e));
    }
  };

  const openConsole = (node: string) => {
    if (!running) {
      flash("deploy the lab to open consoles");
      return;
    }
    setConsoles((c) => (c.includes(node) ? c : [...c, node]));
    setDrawer({ open: true, tab: node });
  };

  // ------------------------------------------------------------------ canvas
  const nodes: DeviceFlowNode[] = useMemo(
    () =>
      Object.entries(lab.nodes).map(([name, n]) => ({
        id: name,
        type: "device" as const,
        position: n.position ?? { x: 0, y: 0 },
        measured: measured[name],
        selected: selection?.kind === "node" && selection.id === name,
        data: {
          name,
          deviceId: n.device,
          device: catalog.devices[n.device],
          state: states[name],
          running,
        },
      })),
    [lab.nodes, measured, selection, states, running, catalog],
  );

  const edges: LinkFlowEdge[] = useMemo(
    () =>
      lab.links.map((l) => ({
        id: linkId(l),
        source: parseEndpoint(l[0]).node,
        target: parseEndpoint(l[1]).node,
        type: "link" as const,
        selected: selection?.kind === "edge" && selection.id === linkId(l),
        data: { a: nativePort(catalog, lab, l[0]), b: nativePort(catalog, lab, l[1]) },
      })),
    [lab, selection, catalog],
  );

  const onNodesChange = (changes: NodeChange<DeviceFlowNode>[]) => {
    let next = lab;
    let changed = false;
    for (const c of changes) {
      if (c.type === "dimensions" && c.dimensions) {
        const dims = c.dimensions;
        setMeasured((m) => ({ ...m, [c.id]: dims }));
      } else if (c.type === "position" && c.position && next.nodes[c.id]) {
        next = { ...next, nodes: { ...next.nodes, [c.id]: { ...next.nodes[c.id], position: c.position } } };
        changed = true;
      } else if (c.type === "select") {
        if (c.selected) setSelection({ kind: "node", id: c.id });
        else setSelection((s) => (s?.kind === "node" && s.id === c.id ? null : s));
      } else if (c.type === "remove") {
        next = removeNode(next, c.id);
        changed = true;
        setSelection(null);
      }
    }
    if (changed) {
      setLab(next);
      setDirty(true);
    }
  };

  const onEdgesChange = (changes: EdgeChange<LinkFlowEdge>[]) => {
    let next = lab;
    for (const c of changes) {
      if (c.type === "select") {
        if (c.selected) setSelection({ kind: "edge", id: c.id });
        else setSelection((s) => (s?.kind === "edge" && s.id === c.id ? null : s));
      } else if (c.type === "remove") {
        next = removeLink(next, c.id);
        setSelection(null);
      }
    }
    if (next !== lab) edit(next);
  };

  const onConnect = (c: Connection) => {
    const res = addLink(lab, catalog, c.source, c.target);
    if (typeof res === "string") flash(res);
    else edit(res);
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const deviceId = e.dataTransfer.getData(DRAG_TYPE);
    const dev = catalog.devices[deviceId];
    if (!dev) return;
    const pos = flow.screenToFlowPosition({ x: e.clientX, y: e.clientY });
    const name = nextNodeName(lab, dev.role);
    const node: LabNode = { device: deviceId, position: { x: pos.x - 60, y: pos.y - 45 } };
    edit({ ...lab, nodes: { ...lab.nodes, [name]: node } });
    setSelection({ kind: "node", id: name });
  };

  const deleteSelection = () => {
    if (selection?.kind === "node") edit(removeNode(lab, selection.id));
    if (selection?.kind === "edge") edit(removeLink(lab, selection.id));
    setSelection(null);
  };

  // ------------------------------------------------------------------ render
  const builtins = labs.filter((l) => l.builtin);
  const designs = labs.filter((l) => !l.builtin);

  return (
    <div className={`app ${drawer.open ? "drawer-open" : ""}`}>
      <header className="topbar">
        <div className="brand">NetLab</div>
        <select
          value={savedName ?? ""}
          onChange={(e) => e.target.value && openLab(e.target.value)}
          title="Open a lab"
        >
          <option value="">{savedName ? "" : "unsaved lab"}</option>
          <optgroup label="Built-in profiles">
            {builtins.map((l) => (
              <option key={l.name} value={l.name}>
                {l.name} {host?.running_labs.includes(l.name) ? "● running" : ""}
              </option>
            ))}
          </optgroup>
          {designs.length > 0 && (
            <optgroup label="Your labs">
              {designs.map((l) => (
                <option key={l.name} value={l.name}>
                  {l.name} {host?.running_labs.includes(l.name) ? "● running" : ""}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        <span className="labname">
          {lab.name}
          {dirty && <span className="dirty" title="unsaved changes"> ●</span>}
          {builtin && <span className="tag">built-in</span>}
          {running && <span className="tag ok">running</span>}
        </span>
        <div className="spacer" />
        <button onClick={newLab}>New</button>
        <button onClick={() => fileInput.current?.click()}>Import</button>
        <input
          ref={fileInput}
          type="file"
          accept=".yml,.yaml"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) importFile(f);
            e.target.value = "";
          }}
        />
        <button onClick={() => save()} disabled={!dirty && !!savedName && !builtin}>
          Save
        </button>
        <button onClick={() => save(true)}>Save as</button>
        {savedName && !builtin && (
          <button className="ghost" onClick={deleteDesign} title="Delete this saved lab file">
            Delete
          </button>
        )}
        <span className="sep" />
        <button onClick={runPlan} disabled={!Object.keys(lab.nodes).length}>
          Plan
        </button>
        <button className="primary" onClick={deploy} disabled={busy || !Object.keys(lab.nodes).length}>
          {running ? "Redeploy" : "Deploy"}
        </button>
        <button className="danger" onClick={destroy} disabled={busy || !running}>
          Destroy
        </button>
        <details className="menu">
          <summary className={savedName && !dirty ? "" : "disabled"}>Export</summary>
          {savedName && !dirty && (
            <div className="menu-items">
              <a href={api.exportUrl(savedName, "lab")}>Lab file (netlab)</a>
              <a href={api.exportUrl(savedName, "topology")}>containerlab topology</a>
              <a href={api.exportUrl(savedName, "ansible")}>Ansible inventory</a>
              <a href={api.exportUrl(savedName, "nornir")}>Nornir hosts</a>
            </div>
          )}
        </details>
      </header>

      {!host?.docker_ok && host && (
        <div className="banner">
          Lab host not ready: {host.docker_error || "Docker not reachable"}. Run <code>netlab doctor</code>.
        </div>
      )}

      <Palette catalog={catalog} host={host} />

      <main className="canvas" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
        <ReactFlow<DeviceFlowNode, LinkFlowEdge>
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          onNodeDoubleClick={(_, n) => openConsole(n.id)}
          onPaneClick={() => setSelection(null)}
          connectionMode={ConnectionMode.Loose}
          connectionRadius={70}
          deleteKeyCode={["Delete", "Backspace"]}
          fitView
          fitViewOptions={{ maxZoom: 1, padding: 0.2 }}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={24} />
          <Controls />
          <MiniMap pannable zoomable style={{ width: 140, height: 90 }} />
        </ReactFlow>
        {!Object.keys(lab.nodes).length && (
          <div className="empty">
            <p>Drag a device from the left to start, or open a built-in lab from the menu above.</p>
          </div>
        )}
        {toast && <div className="toast">{toast}</div>}
      </main>

      <Inspector
        lab={lab}
        catalog={catalog}
        host={host}
        selection={selection}
        plan={plan}
        error={error}
        running={running}
        states={states}
        onLab={(patch) => edit({ ...lab, ...patch })}
        onNode={(name, patch) => edit({ ...lab, nodes: { ...lab.nodes, [name]: { ...lab.nodes[name], ...patch } } })}
        onRename={(from, to) => {
          const res = renameNode(lab, from, to);
          if (typeof res === "string") flash(res);
          else {
            edit(res);
            setSelection({ kind: "node", id: to });
          }
        }}
        onPort={(id, side, port) => {
          const idx = lab.links.findIndex((l) => linkId(l) === id);
          const res = setLinkPort(lab, id, side, port, catalog);
          if (typeof res === "string") flash(res);
          else {
            edit(res);
            setSelection({ kind: "edge", id: linkId(res.links[idx]) }); // the id names its ports
          }
        }}
        onDelete={deleteSelection}
        onConsole={openConsole}
      />

      <section className="drawer">
        <nav className="drawer-tabs">
          <button className="toggle" onClick={() => setDrawer((d) => ({ ...d, open: !d.open }))}>
            {drawer.open ? "▾" : "▸"}
          </button>
          <button className={drawer.tab === "log" ? "active" : ""} onClick={() => setDrawer({ open: true, tab: "log" })}>
            Log {busy && <span className="spinner" />}
          </button>
          {consoles.map((c) => (
            <span key={c} className={`tab ${drawer.tab === c ? "active" : ""}`}>
              <button onClick={() => setDrawer({ open: true, tab: c })}>{c}</button>
              <button
                className="close"
                title="Close console"
                onClick={() => {
                  setConsoles((cs) => cs.filter((x) => x !== c));
                  setDrawer((d) => (d.tab === c ? { ...d, tab: "log" } : d));
                }}
              >
                ×
              </button>
            </span>
          ))}
          <div className="spacer" />
          {job && (
            <span className="muted small">
              {job.action} {job.lab}: {job.done ? (job.ok ? "done" : "failed") : "running"}
            </span>
          )}
        </nav>
        <div className="drawer-body">
          <pre className="log" style={{ display: drawer.tab === "log" ? "block" : "none" }}>
            {log.length ? log.join("\n") : "Deploy and destroy output appears here."}
            <div ref={logEnd} />
          </pre>
          {savedName &&
            consoles.map((c) => (
              <ConsoleTerm key={`${savedName}/${c}`} lab={savedName} node={c} visible={drawer.open && drawer.tab === c} />
            ))}
        </div>
      </section>
    </div>
  );
}
