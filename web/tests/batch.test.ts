import { expect, test } from "vitest";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { crc32, readZip, zipWriter } from "@/lib/zip";

async function zipped() {
  const all: BlobPart[] = [], z = zipWriter(async (b) => { all.push(b as BlobPart); }, new Date(2026, 4, 6, 7, 8, 10));
  await z.add("خط ١.svg", "<svg>" + "x".repeat(5000) + "</svg>", true); await z.add("a/b.bin", new Uint8Array([1, 2, 3, 255])); await z.add("empty.txt", ""); await z.end();
  return new Blob(all);
}
test("checksum", () => expect(crc32(new TextEncoder().encode("123456789"))).toBe(0xcbf43926));
test("what is put in comes out again", async () => {
  const r = await readZip(await zipped());
  expect(r.names).toEqual(["خط ١.svg", "a/b.bin", "empty.txt"]);
  expect(new TextDecoder().decode(await r.bytes("خط ١.svg")).length).toBe(5011); expect([...(await r.bytes("a/b.bin"))]).toEqual([1, 2, 3, 255]); expect((await r.bytes("empty.txt")).length).toBe(0);
});
test("other programs can read it", async () => {
  const f = join(mkdtempSync(join(tmpdir(), "zip-")), "t.zip"); writeFileSync(f, new Uint8Array(await (await zipped()).arrayBuffer()));
  const out = execFileSync("python3", ["-I", "-c", "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; print([(i.filename,i.file_size,i.date_time) for i in z.infolist()])", f], { env: { PYTHONIOENCODING: "utf8", PATH: process.env.PATH! } }).toString();
  expect(out).toContain("('خط ١.svg', 5011, (2026, 5, 6, 7, 8, 10))");
});
test("a damaged file is noticed", async () => {
  const u = new Uint8Array(await (await zipped()).arrayBuffer());
  await expect(readZip(new Blob([u.slice(0, u.length - 40)]))).rejects.toThrow("damaged"); await expect(readZip(new Blob(["hello"]))).rejects.toThrow("damaged");
  const at = new TextDecoder("latin1").decode(u).indexOf("a/b.bin") + 7; u[at] = 9; await expect((await readZip(new Blob([u]))).bytes("a/b.bin")).rejects.toThrow("damaged");
});

// the store itself runs in a page; here with just enough of one to be loaded
test("names and sizes", async () => {
  (globalThis as any).window = globalThis; (globalThis as any).VERSION = "t"; (globalThis as any).DOMMatrix ??= class {}; (globalThis as any).document ??= {};
  const { Batch, nameOf, unique } = await import("@/lib/batch");
  expect(unique(["a", "A", "b", "a", "a (2)"])).toEqual(["a", "A (2)", "b", "a (3)", "a (2) (2)"]);
  const meta = { id: "x", name: "P.pdf", width_in: 20, pages: Array.from({ length: 12 }, () => ({ w: 1440, h: 1000, width_in: 20 })) } as any, source = { id: "x", name: "P.pdf", data: new Blob(), pdf: null, meta } as any;
  expect(nameOf(source, 2, 4, 10)).toBe("P page 03 line 04"); expect(nameOf(source, 2, 1, 1)).toBe("P page 03");
  const b = new Batch(), item = (id: string, x0: number, x1: number, own: any = null) => ({ id, source, page: 0, line: 1, area: [x0, 0, x1, 0.1], name: id, state: "ready", own, settings: { area: [x0, 0, x1, 0.1] }, work: null, mine: { sites: {}, gaps: {}, marks: {}, sag: {} }, keep: true, targetH: 0, edited: null }) as any;
  b.set({ items: [item("a", 0, 0.5), item("b", 0, 0.8), item("c", 0, 0.2, { percent: 50 })] });
  const all = () => b.snap.items.map((i) => b.size(i));
  expect(all()).toEqual([[10, 12.5], [16, 20], [4, 6]]);
  b.choose({ mode: "equal" }, new Set()); expect(all()).toEqual([[10, 16], [16, 16], [4, 16]]);
  b.choose({ wide: 12 }, new Set()); expect(all()).toEqual([[10, 12], [16, 16], [4, 12]]);
  b.choose({ mode: "exact", written: 40, needed: 50 }, new Set(["a"])); expect(all()[0]).toEqual([40, 50]); expect(all()[1]).toEqual([16, 16]);
  b.common(new Set(["a"])); expect(all()[0]).toEqual([10, 12]);
  b.remove(new Set(["b"])); expect(b.snap.items.map((i) => i.id)).toEqual(["a", "c"]); b.bringBack(); expect(b.snap.items.map((i) => i.id)).toEqual(["a", "b", "c"]);
});
