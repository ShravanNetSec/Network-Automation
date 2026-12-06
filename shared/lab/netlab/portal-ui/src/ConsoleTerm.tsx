import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { useEffect, useRef } from "react";
import { api } from "./api";

/** One node's CLI over a WebSocket. Stays mounted (hidden) while its tab is not shown. */
export function ConsoleTerm({ lab, node, visible }: { lab: string; node: string; visible: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const fit = useRef<FitAddon | null>(null);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const term = new Terminal({
      fontFamily: "Cascadia Mono, Consolas, ui-monospace, monospace",
      fontSize: 13,
      cursorBlink: true,
      scrollback: 5000,
      theme: { background: "#0f1115" },
    });
    const f = new FitAddon();
    term.loadAddon(f);
    term.open(el);
    f.fit();
    fit.current = f;
    term.writeln(`\x1b[90mconnecting to ${node}...\x1b[0m`);
    const ws = new WebSocket(api.consoleUrl(lab, node, term.rows, term.cols));
    ws.binaryType = "arraybuffer";
    ws.onopen = () => term.focus();
    ws.onmessage = (e) =>
      term.write(typeof e.data === "string" ? e.data : new Uint8Array(e.data as ArrayBuffer));
    ws.onclose = () => term.writeln("\r\n\x1b[90m[disconnected]\x1b[0m");
    const sub = term.onData((d) => ws.readyState === WebSocket.OPEN && ws.send(d));
    const ro = new ResizeObserver(() => f.fit());
    ro.observe(el);
    return () => {
      ro.disconnect();
      sub.dispose();
      ws.close();
      term.dispose();
    };
  }, [lab, node]);

  useEffect(() => {
    if (visible) requestAnimationFrame(() => fit.current?.fit());
  }, [visible]);

  return <div className="term" ref={host} style={{ display: visible ? "block" : "none" }} />;
}
