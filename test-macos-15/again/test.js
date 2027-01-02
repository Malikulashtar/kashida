// The saved batch, opened from Finder in a new Kashida: everything is there, and it can be exported at once.
const wait = (ms) => new Promise((r) => setTimeout(r, ms)), $ = (q) => document.querySelector(q), $$ = (q) => [...document.querySelectorAll(q)], out = [], T = (n, ok, m = "") => out.push(`${ok ? "ok  " : "FAIL"} ${n} ${m}`);
const until = async (what, f, s = 90) => { const t = Date.now(); while (!f()) { if (Date.now() - t > s * 1000) throw new Error("waited too long: " + what + " / " + ($(".toast")?.innerText ?? document.body.innerText.slice(0, 200))); await wait(80); } await wait(150); };
try {
  await until("the batch", () => $(".brow") && !window.kashida.batch.snap.busy); const s = window.kashida.batch.snap; T("batch opened again", s.items.length >= 4 && s.items.every((i) => i.state === "ready") && /Own Kashidas/.test($(".brow").innerText), `${s.items.length} texts`); T("nothing to save yet", !s.changed);
  window.kashida.run("export"); await until("dialog", () => $("dialog[open]")); const t = Date.now(); $$("button").find((b) => b.innerText.trim() === "Choose the folder").click(); await until("export", () => $("dialog[open] .note")); T("exported without reading the pages again", /^\d+ files are in/.test($("dialog[open] .note").innerText), `${Date.now() - t} ms ${$("dialog[open] .note").innerText}`); $$("button").find((b) => b.innerText.trim() === "Close").click();
  window.kashida.run("save"); await until("saved", () => /Batch saved/.test($(".toast")?.innerText ?? "") || $(".toast:not(.calm)")); T("saved in its own place", /Batch saved/.test($(".toast").innerText), $(".toast").innerText);
  await wait(200); await window.kashida.flush();
} catch (e) { T("run", false, String(e?.message ?? e)); }
return out.join("\n");
