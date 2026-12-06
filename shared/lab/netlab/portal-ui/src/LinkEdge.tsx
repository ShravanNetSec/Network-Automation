import {
  BaseEdge,
  EdgeLabelRenderer,
  useInternalNode,
  type Edge,
  type EdgeProps,
  type InternalNode,
} from "@xyflow/react";

export type LinkEdgeData = { a: string; b: string };
export type LinkFlowEdge = Edge<LinkEdgeData, "link">;

function center(n: InternalNode): { x: number; y: number } {
  const p = n.internals.positionAbsolute;
  return { x: p.x + (n.measured.width ?? 0) / 2, y: p.y + (n.measured.height ?? 0) / 2 };
}

/** A straight cable from node centre to node centre, with the port name near each end. */
export function LinkEdge({ id, source, target, data, selected }: EdgeProps<LinkFlowEdge>) {
  const s = useInternalNode(source);
  const t = useInternalNode(target);
  if (!s || !t) return null;
  const a = center(s);
  const b = center(t);
  const at = (f: number) => ({ x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f });
  const la = at(0.3);
  const lb = at(0.7);
  return (
    <>
      <BaseEdge
        id={id}
        path={`M ${a.x} ${a.y} L ${b.x} ${b.y}`}
        className={selected ? "cable selected" : "cable"}
        interactionWidth={16}
      />
      <EdgeLabelRenderer>
        <div
          className="port-label nodrag nopan"
          style={{ transform: `translate(-50%, -50%) translate(${la.x}px, ${la.y}px)` }}
        >
          {data?.a}
        </div>
        <div
          className="port-label nodrag nopan"
          style={{ transform: `translate(-50%, -50%) translate(${lb.x}px, ${lb.y}px)` }}
        >
          {data?.b}
        </div>
      </EdgeLabelRenderer>
    </>
  );
}
