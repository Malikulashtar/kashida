/** PDF pages through pdf.js: curves where the page is drawn, a picture where it is a scan. */
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.min.mjs";
import * as worker from "pdfjs-dist/legacy/build/pdf.worker.min.mjs";
(globalThis as any).pdfjsWorker = worker;                          // runs inside this file; nothing to download

export type PdfPage = { w: number; h: number; width_in: number };
export type Pdf = Awaited<ReturnType<typeof openPdf>>;
type M = number[];
const mul = (a: M, b: M): M => [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]];
const MOST = 60e6, O = pdfjs.OPS as Record<string, number>;

export async function openPdf(data: ArrayBuffer) {
  let doc: any;
  try { doc = await pdfjs.getDocument({ data: new Uint8Array(data.slice(0)), isEvalSupported: false, verbosity: 0, disableFontFace: false }).promise; }
  catch { throw new Error("This PDF cannot be opened (damaged or password protected)."); }
  const pages: PdfPage[] = [];
  for (let i = 1; i <= doc.numPages; i++) { const v = (await doc.getPage(i)).getViewport({ scale: 1 }); pages.push({ w: v.width, h: v.height, width_in: v.width / 72 }); }
  return { pages, page: (n: number) => decode(doc, n), close: () => doc.destroy() };
}

async function decode(doc: any, n: number): Promise<{ args: any; data?: ArrayBuffer }> {
  const pg = await doc.getPage(n + 1), v = pg.getViewport({ scale: 1 }), W = v.width, H = v.height, { fnArray: F, argsArray: A } = await pg.getOperatorList();
  let g = { m: v.transform as M, fill: [0, 0, 0], line: [0, 0, 0], lw: 1, fa: 1, sa: 1, cap: 0, join: 0 }, path: { closed: boolean; segs: number[][] }[] = [], text = 0, images = 0, dpi = 300, big = 0;
  const stack: (typeof g)[] = [], shapes: any[] = [];
  const at = (x: number, y: number) => [g.m[0] * x + g.m[2] * y + g.m[4], g.m[1] * x + g.m[3] * y + g.m[5]];
  const pic = (w: number) => { const a = Math.hypot(g.m[0], g.m[1]), part = Math.abs(g.m[0] * g.m[3] - g.m[1] * g.m[2]) / (W * H); images += part; if (w > 1 && part > big) { big = part; dpi = Math.min(1200, Math.max(60, w / Math.max(a / 72, 0.1))); } };
  const build = (ops: number[], c: number[]) => {
    let i = 0, cur: number[][] = [], p = [0, 0], s = [0, 0];
    const flush = (closed: boolean) => { if (cur.length) path.push({ closed, segs: cur }); cur = []; };
    const line = (q: number[]) => { cur.push([...p, ...q]); p = q; };
    for (const o of ops) {
      if (o === O.moveTo) { flush(false); p = s = at(c[i], c[i + 1]); i += 2; }
      else if (o === O.lineTo) { line(at(c[i], c[i + 1])); i += 2; }
      else if (o === O.curveTo) { const q = at(c[i + 4], c[i + 5]); cur.push([...p, ...at(c[i], c[i + 1]), ...at(c[i + 2], c[i + 3]), ...q]); p = q; i += 6; }
      else if (o === O.curveTo2) { const q = at(c[i + 2], c[i + 3]); cur.push([...p, ...p, ...at(c[i], c[i + 1]), ...q]); p = q; i += 4; }
      else if (o === O.curveTo3) { const q = at(c[i + 2], c[i + 3]); cur.push([...p, ...at(c[i], c[i + 1]), ...q, ...q]); p = q; i += 4; }
      else if (o === O.rectangle) { const [x, y, w, h] = c.slice(i, i + 4); i += 4; flush(false); p = s = at(x, y); line(at(x + w, y)); line(at(x + w, y + h)); line(at(x, y + h)); line(s); flush(true); }
      else if (o === O.closePath) { if (cur.length && Math.hypot(p[0] - s[0], p[1] - s[1]) > 1e-6) line(s); flush(true); p = s; }
    }
    flush(false);
  };
  const paint = (fill: boolean, stroke: boolean, evenodd = false) => {
    if (path.length) shapes.push({ contours: path.map((c) => { const a = c.segs[0], b = c.segs.at(-1)!; if (stroke || c.closed) return c; return { closed: true, segs: Math.hypot(a[0] - b.at(-2)!, a[1] - b.at(-1)!) > 1e-6 ? [...c.segs, [b.at(-2)!, b.at(-1)!, a[0], a[1]]] : c.segs }; }),
      fill: fill ? g.fill : null, stroke: stroke ? g.line : null, stroke_width: g.lw * Math.sqrt(Math.abs(g.m[0] * g.m[3] - g.m[1] * g.m[2])), evenodd, fill_opacity: g.fa, stroke_opacity: g.sa, cap: g.cap, join: g.join });
    path = [];
  };
  for (let i = 0; i < F.length; i++) {
    const f = F[i], a = A[i];
    if (f === O.save) stack.push({ ...g });
    else if (f === O.restore) g = stack.pop() ?? g;
    else if (f === O.transform) g = { ...g, m: mul(g.m, a) };
    else if (f === O.paintFormXObjectBegin) { stack.push({ ...g }); if (a[0]) g = { ...g, m: mul(g.m, a[0]) }; }
    else if (f === O.paintFormXObjectEnd) g = stack.pop() ?? g;
    else if (f === O.setFillRGBColor) g = { ...g, fill: [a[0], a[1], a[2]] };
    else if (f === O.setStrokeRGBColor) g = { ...g, line: [a[0], a[1], a[2]] };
    else if (f === O.setLineWidth) g = { ...g, lw: a[0] };
    else if (f === O.setLineCap) g = { ...g, cap: a[0] };
    else if (f === O.setLineJoin) g = { ...g, join: a[0] };
    else if (f === O.setGState) { for (const [k, x] of a[0]) { if (k === "ca") g = { ...g, fa: x }; if (k === "CA") g = { ...g, sa: x }; if (k === "LW") g = { ...g, lw: x }; } }
    else if (f === O.constructPath) build(a[0], a[1]);
    else if (f === O.fill) paint(true, false); else if (f === O.eoFill) paint(true, false, true);
    else if (f === O.stroke || f === O.closeStroke) paint(false, true);
    else if (f === O.fillStroke || f === O.closeFillStroke) paint(true, true); else if (f === O.eoFillStroke || f === O.closeEOFillStroke) paint(true, true, true);
    else if (f === O.endPath) path = [];
    else if (f === O.showText) text++;
    else if (f === O.paintImageXObject || f === O.paintInlineImageXObject || f === O.paintImageMaskXObject) pic(typeof a[1] === "number" ? a[1] : a[0]?.width ?? 0);
  }
  const head = { page: n, w: W, h: H, width_in: W / 72 };
  const drawn = shapes.filter((s) => s.contours.some((c: any) => c.segs.length > 5 || c.segs.some((q: number[]) => q.length > 4)));
  if (images <= 0.25 && drawn.length) return { args: { ...head, shapes, warnings: text ? ["Live text in the PDF is ignored; convert it to outlines first."] : [] } };
  dpi = Math.min(dpi, Math.sqrt(MOST / ((W / 72) * (H / 72))), 16000 / (Math.max(W, H) / 72));
  const cv = document.createElement("canvas"), vp = pg.getViewport({ scale: dpi / 72 });
  cv.width = Math.round(vp.width); cv.height = Math.round(vp.height);
  const cx = cv.getContext("2d", { willReadFrequently: true })!; cx.fillStyle = "#fff"; cx.fillRect(0, 0, cv.width, cv.height);
  await pg.render({ canvasContext: cx, viewport: vp }).promise;
  const d = cx.getImageData(0, 0, cv.width, cv.height).data.buffer as ArrayBuffer, args = { ...head, px_w: cv.width, px_h: cv.height };
  cv.width = cv.height = 0; pg.cleanup();
  return { args, data: d };
}
