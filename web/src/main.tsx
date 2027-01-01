import { createRoot } from "react-dom/client";
import App from "./App";
import { front } from "./engine";
createRoot(document.getElementById("root")!).render(<App />);
setTimeout(() => front.start(), 60);                                              // the first screen comes first
