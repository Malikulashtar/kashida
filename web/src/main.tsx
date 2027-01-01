import { createRoot } from "react-dom/client";
import App from "./App";
import { start } from "./engine";
createRoot(document.getElementById("root")!).render(<App />);
setTimeout(start, 60);                                              // the first screen comes first
