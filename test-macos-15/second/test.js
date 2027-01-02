// Second run: opens a file the first run saved, handed over the way Finder does.
const wait = (ms) => new Promise((r) => setTimeout(r, ms)), $ = (q) => document.querySelector(q), t = Date.now();
while (!($(".plan") && !$(".spin")) && Date.now() - t < 90000 && !$(".toast")) await wait(100);
await wait(300); const text = [...document.querySelectorAll(".plan")].map((p) => p.innerText.replace(/\n/g, " | ")).join(" // ");
return text ? `ok   opened from Finder ${text} ${$(".list")?.innerText.replace(/\s+/g, " ")}` : `FAIL ${$(".toast")?.innerText ?? document.body.innerText.slice(0, 200)}`;
