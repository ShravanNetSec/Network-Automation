import { ReactFlowProvider } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api";
import App from "./App";
import "./styles.css";
import type { Catalog } from "./types";

function Root() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.catalog().then(setCatalog, (e: Error) => setError(e.message));
  }, []);
  if (error) return <div className="fatal">Cannot reach the portal API: {error}</div>;
  if (!catalog) return <div className="fatal">Loading…</div>;
  return (
    <ReactFlowProvider>
      <App catalog={catalog} />
    </ReactFlowProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
