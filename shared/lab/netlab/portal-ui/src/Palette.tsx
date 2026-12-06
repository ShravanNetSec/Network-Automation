import { RoleIcon } from "./DeviceNode";
import type { Catalog, HostInfo } from "./types";

export const DRAG_TYPE = "application/x-netlab-device";

const VENDOR: Record<string, string> = {
  cisco: "Cisco",
  paloalto: "Palo Alto Networks",
  arista: "Arista",
  nokia: "Nokia",
  frr: "Open source",
  linux: "Hosts",
};

export function Palette({ catalog, host }: { catalog: Catalog; host: HostInfo | null }) {
  const groups = new Map<string, [string, Catalog["devices"][string]][]>();
  for (const [id, d] of Object.entries(catalog.devices)) {
    const key = VENDOR[d.vendor] ?? d.vendor;
    groups.set(key, [...(groups.get(key) ?? []), [id, d]]);
  }
  return (
    <aside className="palette">
      <h2>Devices</h2>
      <p className="hint">Drag onto the canvas.</p>
      {[...groups.entries()].map(([vendor, devs]) => (
        <section key={vendor}>
          <h3>{vendor}</h3>
          {devs.map(([id, d]) => {
            const img = host?.images[id];
            const ready = img?.ready;
            return (
              <div
                key={id}
                className="palette-item"
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.setData(DRAG_TYPE, id);
                  e.dataTransfer.effectAllowed = "copy";
                }}
                title={ready === false ? `Image not built: ${d.get_image}` : d.title}
              >
                <RoleIcon role={d.role} size={22} />
                <div className="palette-text">
                  <div className="palette-title">{d.title}</div>
                  <div className="palette-meta">
                    <span>{d.ram_mb >= 1024 ? `${(d.ram_mb / 1024).toFixed(1)} GB` : `${d.ram_mb} MB`}</span>
                    {d.uses_kvm && <span className="tag kvm">VM</span>}
                    {host && (
                      <span className={`tag ${ready ? "ok" : "warn"}`}>
                        {ready ? "image ready" : "no image"}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </section>
      ))}
      {Object.keys(catalog.planned).length > 0 && (
        <section>
          <h3>Not available yet</h3>
          {Object.entries(catalog.planned).map(([id, p]) => (
            <div key={id} className="palette-item disabled" title={p.reason}>
              <div className="palette-text">
                <div className="palette-title">{p.title}</div>
                <div className="palette-meta">{p.reason}</div>
              </div>
            </div>
          ))}
        </section>
      )}
    </aside>
  );
}
