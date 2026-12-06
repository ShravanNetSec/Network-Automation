import { Handle, Position, useConnection, type Node, type NodeProps } from "@xyflow/react";
import type { Device, NodeState, Role } from "./types";

export type DeviceNodeData = {
  name: string;
  deviceId: string;
  device: Device | undefined;
  state: NodeState | undefined;
  running: boolean;
};
export type DeviceFlowNode = Node<DeviceNodeData, "device">;

export function stateOf(s: NodeState | undefined, running: boolean): { cls: string; label: string } {
  if (!running) return { cls: "idle", label: "not deployed" };
  if (!s) return { cls: "absent", label: "not running" };
  if (s.state !== "running") return { cls: "down", label: s.state || "stopped" };
  if (s.health === "starting") return { cls: "booting", label: "booting" };
  if (s.health === "unhealthy") return { cls: "down", label: "unhealthy" };
  return { cls: "up", label: s.health || "running" };
}

export function RoleIcon({ role, size = 30 }: { role: Role | undefined; size?: number }) {
  const s = size;
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 1.6 } as const;
  switch (role) {
    case "router":
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <circle cx="16" cy="16" r="12" {...common} />
          <path d="M10 13h8l-3-3M22 19h-8l3 3" {...common} />
        </svg>
      );
    case "switch":
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <rect x="4" y="8" width="24" height="16" rx="2" {...common} />
          <path d="M9 13h12l-2.5-2.5M23 19H11l2.5 2.5" {...common} />
        </svg>
      );
    case "firewall":
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <rect x="4" y="7" width="24" height="18" rx="1.5" {...common} />
          <path d="M4 13h24M4 19h24M12 7v6M20 13v6M12 19v6" {...common} />
        </svg>
      );
    case "manager":
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <rect x="5" y="6" width="22" height="15" rx="1.5" {...common} />
          <path d="M11 26h10M16 21v5M9 16l4-4 3 3 6-6" {...common} />
        </svg>
      );
    case "wlc":
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <path d="M8 14a11 11 0 0 1 16 0M11 18a6.5 6.5 0 0 1 10 0" {...common} />
          <circle cx="16" cy="22" r="2" {...common} />
        </svg>
      );
    default:
      return (
        <svg width={s} height={s} viewBox="0 0 32 32" aria-hidden>
          <rect x="6" y="7" width="20" height="13" rx="1.5" {...common} />
          <path d="M12 25h8M16 20v5" {...common} />
        </svg>
      );
  }
}

export function DeviceNode({ data, selected }: NodeProps<DeviceFlowNode>) {
  const connecting = useConnection((c) => c.inProgress);
  const st = stateOf(data.state, data.running);
  return (
    <div className={`device ${selected ? "selected" : ""} role-${data.device?.role ?? "host"}`}>
      {/* the whole node accepts a link drop; the dot starts one */}
      <Handle
        type="target"
        position={Position.Top}
        className="drop-target"
        style={{ pointerEvents: connecting ? "all" : "none" }}
        isConnectableStart={false}
      />
      <div className="device-icon">
        <RoleIcon role={data.device?.role} />
        {data.device?.uses_kvm && <span className="tag kvm">VM</span>}
      </div>
      <div className="device-name">{data.name}</div>
      <div className="device-kind" title={data.device?.title}>
        {data.deviceId}
      </div>
      <div className={`badge ${st.cls}`} title={data.state?.status ?? st.label}>
        <span className="dot" />
        {st.label}
      </div>
      <Handle type="source" position={Position.Right} className="link-dot" title="drag to link" />
    </div>
  );
}
