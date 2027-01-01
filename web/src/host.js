/* Runs the engine. This text becomes a worker of its own, so the page never freezes while it
   works; where workers are not allowed the same code runs inside the page. */
function engineHost(post) {
  let call = null, mem = null, ready = null;
  const url = (name, type) => URL.createObjectURL(new Blob([mem[name]], { type }));
  const script = (name) => {
    const u = url(name, "text/javascript");
    if (typeof importScripts === "function") { importScripts(u); return Promise.resolve(); }
    return new Promise((ok, no) => { const s = document.createElement("script"); s.src = u; s.onload = ok; s.onerror = () => no(new Error("A part of the engine could not be loaded.")); document.head.append(s); });
  };
  async function start(files) {
    mem = files;
    const say = (share) => post({ progress: share });
    const real = globalThis.fetch;
    // everything the runtime asks for is already here; nothing is ever fetched from the network
    globalThis.fetch = (u, o) => { const n = String(u && u.url || u).split("/").pop(); return mem[n] ? Promise.resolve(new Response(mem[n], { headers: { "Content-Type": n.endsWith(".wasm") ? "application/wasm" : "application/octet-stream" } })) : real ? real(u, o) : Promise.reject(new Error(n)); };
    await script("pyodide.js"); await script("pyodide.asm.js"); say(0.1);
    const base = "https://engine.invalid/";
    const py = await globalThis.loadPyodide({ indexURL: base, lockFileContents: new TextDecoder().decode(mem["pyodide-lock.json"]), packageBaseUrl: base });
    say(0.45);
    await py.loadPackage(["numpy", "opencv-python", "pillow"], { messageCallback() {}, checkIntegrity: false }); say(0.8);
    py.unpackArchive(mem["app.zip"].buffer, "zip", { extractDir: "/app" });
    py.runPython("import sys; sys.path.insert(0, '/app'); import bridge; bridge.warm()");
    call = py.globals.get("bridge").call;
    globalThis.engineMemory = () => py._module.HEAPU8.length;       // for the tests
    mem = null; say(1);
    post({ ready: true });
  }
  return async (m) => {
    if (m.ping) return post({ id: m.id });
    if (m.files) { ready = start(m.files); try { await ready; } catch (e) { post({ dead: String(e && e.message || e) }); } return; }
    try {
      await ready;
      const [error, json, blob, missing] = call(m.name, JSON.stringify(m.args || {}), m.data ? new Uint8Array(m.data) : undefined);
      post({ id: m.id, error, json, blob, missing }, blob ? [blob.buffer] : []);
    } catch (e) { post({ id: m.id, fatal: true, error: /memory|allocat|out of bounds/i.test(String(e)) ? "This is too large for the memory of a web page. Choose a smaller part or a lower resolution." : "The engine stopped on this file and was started again. Your work is still here. Try a smaller part." }); }
  };
}
