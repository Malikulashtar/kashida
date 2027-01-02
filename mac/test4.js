// A batch: opened from Finder as a folder and a PDF together, worked through, exported into a folder and saved in one file.
const wait = (ms) => new Promise((r) => setTimeout(r, ms)), $ = (q) => document.querySelector(q), $$ = (q) => [...document.querySelectorAll(q)], out = [], T = (n, ok, m = "") => out.push(`${ok ? "ok  " : "FAIL"} ${n} ${m}`);
const until = async (what, f, s = 120) => { const t = Date.now(); while (!f()) { if (Date.now() - t > s * 1000) throw new Error("waited too long: " + what + " / " + ($(".toast")?.innerText ?? $("dialog[open]")?.innerText ?? document.body.innerText.slice(0, 200))); await wait(80); } await wait(150); };
const rows = () => $$(".brow").map((e) => e.querySelector(".name").innerText + ": " + e.querySelector(".how").innerText.replace(/\s+/g, " ")), press = (t) => { const b = $$("button").find((b) => b.innerText.trim() === t); if (!b) throw new Error("no button " + t); b.click(); };
const done = () => until("the batch", () => { const q = window.kashida.batch, s = q.snap; return s.items.length && !s.busy && !s.running && s.items.every((i) => i.state !== "working" && !q.stale(i)); });
window.addEventListener("error", (e) => T("no errors", false, e.message));
try {
  const t = Date.now(); await until("the list", () => $(".brow")); await done(); const n = rows().length;
  T("batch from Finder", n >= 4 && !rows().some((r) => /damaged|wrong|cannot/.test(r)), `${n} texts in ${Math.round((Date.now() - t) / 1000)} s with ${navigator.hardwareConcurrency} processors: ${rows().join(" // ")}`);
  $$(".choices button")[2].click(); await done(); T("another version for all", window.kashida.batch.snap.common.version === "extended", rows()[0]);
  $$(".brow")[0].click(); await until("the first text", () => $(".plan") && !$(".spin")); $$(".sidetabs button").find((b) => /Kashidas/.test(b.innerText)).click(); await wait(200); $(".list .plus").closest("button").click(); await wait(300); T("own Kashida in one of them", !!$(".pick")); window.kashida.run("batch"); await until("back", () => $(".brow")); T("the list knows of it", /Own Kashidas/.test($(".brow").innerText));
  window.kashida.run("export"); await until("dialog", () => $("dialog[open]")); press("Choose the folder"); await until("export", () => $("dialog[open] .note")); T("everything into a folder", new RegExp(`^${n} files are in`).test($("dialog[open] .note").innerText), $("dialog[open] .note").innerText);
  press("PDF"); press("In one ZIP file"); await wait(200); press("Save ZIP file"); await until("zip", () => /zip”|Not|Stopped/.test($("dialog[open] .note")?.innerText ?? "")); T("everything in one ZIP", /^\d+ files are in “.*zip”/.test($("dialog[open] .note").innerText), $("dialog[open] .note").innerText); press("Close"); await wait(200);
  window.kashida.run("save"); await until("saved", () => /Batch saved/.test($(".toast")?.innerText ?? "") || $(".toast:not(.calm)")); T("batch saved", /Batch saved/.test($(".toast").innerText) && !window.kashida.batch.snap.changed, $(".toast").innerText);
  await wait(200); await window.kashida.flush();
} catch (e) { T("run", false, String(e?.message ?? e)); }
return out.join("\n");
