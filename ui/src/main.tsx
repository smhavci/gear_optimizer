import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./theme/tokens.css";

const root = document.getElementById("root");
if (root === null) {
  throw new Error("The page has no element to draw into");
}
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
