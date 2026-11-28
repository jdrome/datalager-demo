import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/roboto-slab/700.css";
import "./styles.css";
import { AuthProvider } from "./auth";
import { applyTheme, PrefsProvider, storedTheme } from "./prefs";
import App from "./App";

// Use the theme this browser last chose before anything is drawn, so the page never flashes the wrong colours.
applyTheme(storedTheme());

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <PrefsProvider>
          <App />
        </PrefsProvider>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
