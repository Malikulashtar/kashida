// Started again without any file: the batch that was open last is offered, and comes back as it was.
const wait = (ms) => new Promise((r) => setTimeout(r, ms)), $ = (q) => document.querySelector(q), $$ = (q) => [...document.querySelectorAll(q)], out = [], T = (n, ok, m = "") => out.push(`${ok ? "ok  " : "FAIL"} ${n} ${m}`);
const until = async (what, f, s = 60) => { const t = Date.now(); while (!f()) { if (Date.now() - t > s * 1000) throw new Error("waited too long: " + what + " / " + document.body.innerText.slice(0, 300)); await wait(80); } await wait(150); };
try {
  const old = () => $$(".big-btn").find((b) => /Continue the batch/.test(b.innerText)); await until("the offer", old, 15); T("the last batch is offered", true, old().innerText); const t = Date.now(); old().click();
  await until("the batch", () => $(".brow") && !window.kashida.batch.snap.busy); const s = window.kashida.batch.snap; T("it is there again", s.items.length >= 4 && s.items.every((i) => i.state === "ready") && /Own Kashidas/.test($(".brow").innerText), `${s.items.length} texts in ${Date.now() - t} ms`);
  $$(".brow")[0].click(); await until("the first text", () => $(".plan") && !$(".spin")); T("the texts stand at the side", $$(".cell").length >= 4, String($$(".cell").length));
} catch (e) { T("run", false, String(e?.message ?? e)); }
return out.join("\n");
