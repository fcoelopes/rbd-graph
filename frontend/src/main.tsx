import React from "react";
import ReactDOM from "react-dom/client";
import "@xyflow/react/dist/style.css";
import "./styles.css";
import "./theme.css";
import "./studio.css";
import "./dashboard.css";
import { App } from "./App";

console.info("rbd-graph UI loaded", "2026-06-16T23:08");

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
