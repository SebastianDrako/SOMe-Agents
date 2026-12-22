import { hydrateRoot } from "react-dom/client";
import { App } from "./ssr-app.jsx";
hydrateRoot(document.getElementById("root"), <App />);
