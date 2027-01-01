// Runs inside the finished Mac app (see SelfTest in main.swift): uses it like a person and says what worked.
const out = [], T = (name, ok, more = "") => out.push(`${ok ? "ok  " : "FAIL"} ${name} ${more}`), $ = (q) => document.querySelector(q), $$ = (q) => [...document.querySelectorAll(q)];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (what, f, s = 90) => { const t = Date.now(); while (!f()) { if (Date.now() - t > s * 1000) throw new Error("waited too long: " + what + " / " + ($(".toast")?.innerText ?? "")); await wait(60); } await wait(150); };
const button = (t) => $$("button").find((b) => b.innerText.trim() === t), press = (t) => { const b = button(t); if (!b) throw new Error("no button " + t); b.click(); };
const still = () => until("quiet", () => $(".plan") && !$(".spin")), plans = () => $$(".plan").map((p) => p.innerText.replace(/\n/g, " | ")).join(" // ");
window.addEventListener("error", (e) => T("no errors", false, e.message));
Element.prototype.setPointerCapture = () => {};
const clickAt = (el, x, y) => { for (const k of ["pointerdown", "pointerup"]) el.dispatchEvent(new PointerEvent(k, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0, isPrimary: true })); };
try {
  T("browser engine", true, navigator.userAgent);
  let t = performance.now(); press("Try it with a sample line"); await still(); T("sample line, straight to the Kashidas", true, `${Math.round(performance.now() - t)} ms: ${plans()}`);
  T("no vector step", !/vector/i.test(document.body.innerText));
  const first = plans(); $(".list .plus").closest("button").click(); await wait(300); T("a place from the list", +$("#length")?.value > 0); window.kashida.run("undo"); await wait(200); T("undo from the menu", plans() === first);
  // any stroke: try points on the letters of the After picture until one opens
  const pane = $$(".pane > svg")[1], r = pane.querySelector("g > rect").getBoundingClientRect(); let own = false, tries = 0;
  for (let i = 1; i < 60 && !own; i++) for (const fy of [0.55, 0.62, 0.7, 0.76]) {
    const x = r.left + (r.width * ((i * 23) % 60)) / 60, y = r.top + r.height * fy; if (!document.elementFromPoint(x, y)?.classList.contains("ink")) continue;
    tries++; clickAt(pane, x, y); await wait(80); await still(); own = /Your own place/.test($(".pick")?.innerText ?? ""); if (own) break; if (plans() !== first) { window.kashida.run("undo"); await wait(120); }
    if (tries > 14) break;
  }
  T("a stroke of my own choice", own, `after ${tries} clicks`); T("needed width kept", /100% of the width/.test(plans()), plans());
  window.kashida.run("export"); await until("dialog", () => $("dialog[open]")); press("Check my letters"); await until("check", () => $("dialog[open] .note")); T("letters", /100%/.test($("dialog[open] .note").innerText), $("dialog[open] .note").innerText);
  for (const f of ["SVG", "PDF", "PNG", "TIFF", "JPEG"]) { $$("dialog[open] .seg button").find((b) => b.innerText.trim().toUpperCase().startsWith(f.slice(0, 3)) || (f === "JPEG" && /^jp/i.test(b.innerText.trim()))).click(); await wait(120); const s = $$("dialog[open] .acts button").at(-1); s.click(); await until("save started", () => s.disabled || $("dialog[open] .note")?.innerText === "Saved.", 5); await until("save " + f, () => !s.disabled && $("dialog[open] .note")); T("save " + f, $("dialog[open] .note").innerText === "Saved.", $("dialog[open] .note").innerText); }
  press("Close"); await wait(100); window.kashida.run("save"); await until("project", () => /Project saved/.test($(".foot").innerText) || $(".toast")); T("project saved", /Project saved/.test($(".foot").innerText));
  await wait(200);
} catch (e) { T("run", false, String(e?.message ?? e)); }
return out.join("\n");
