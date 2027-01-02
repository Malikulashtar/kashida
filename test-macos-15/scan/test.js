// Third run: a scanned PDF of two pages. Turn the page, drag a box around one line, go on to the Kashidas.
const wait = (ms) => new Promise((r) => setTimeout(r, ms)), $ = (q) => document.querySelector(q), $$ = (q) => [...document.querySelectorAll(q)], out = [], T = (n, ok, m = "") => out.push(`${ok ? "ok  " : "FAIL"} ${n} ${m}`);
const until = async (what, f, s = 90) => { const t = Date.now(); while (!f()) { if (Date.now() - t > s * 1000) throw new Error("waited too long: " + what + " / " + ($(".toast")?.innerText ?? document.body.innerText.slice(0, 200))); await wait(80); } await wait(150); };
const page = () => until("the page", () => $(".croppage img")?.naturalWidth > 50 && !$(".spin"));
Element.prototype.setPointerCapture = () => {};
try {
  await page(); const first = $(".croppage img").src; T("scanned PDF opens", true);
  $$("button").find((b) => /›|Next/.test(b.innerText + (b.ariaLabel ?? b.getAttribute("aria-label") ?? ""))).click(); await wait(200); await page(); T("page 2", $(".croppage img").src !== first);
  const c = $("[data-testid=crop]"), r = c.getBoundingClientRect(), to = (k, x, y) => c.dispatchEvent(new PointerEvent(k, { bubbles: true, clientX: r.x + r.width * x, clientY: r.y + r.height * y, pointerId: 1, button: 0, buttons: 1, isPrimary: true }));
  to("pointerdown", 0.06, 0.365); for (let i = 1; i <= 6; i++) to("pointermove", 0.06 + (0.88 * i) / 6, 0.365 + (0.15 * i) / 6); to("pointerup", 0.94, 0.515); await wait(200);
  const t = Date.now(); $$("button").find((b) => b.innerText.trim() === "Use this text").click(); await until("the Kashidas", () => $(".plan") && !$(".spin"));
  T("box to Kashidas", true, `${Date.now() - t} ms ${$$(".plan").map((p) => p.innerText.replace(/\n/g, " | ")).join(" // ")}`);
  const n = $$(".list .item").length; T("places found", n > 2, String(n));
} catch (e) { T("run", false, String(e?.message ?? e)); }
return out.join("\n");
