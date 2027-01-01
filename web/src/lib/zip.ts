/** ZIP files, written piece by piece and read without unpacking what is not needed. */
const TABLE = Uint32Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
export function crc32(b: Uint8Array, c = 0) { c = ~c; for (let i = 0; i < b.length; i++) c = TABLE[(c ^ b[i]) & 255] ^ (c >>> 8); return ~c >>> 0; }
const MOST = 0xffffffff, TOO = "This is too much for one ZIP file (4 GB). Save into a folder, or in smaller groups.";
const through = async (b: Blob, t: CompressionStream | DecompressionStream) => new Uint8Array(await new Response(b.stream().pipeThrough(t as any)).arrayBuffer());

export function zipWriter(write: (b: Uint8Array | Blob) => Promise<void>, when = new Date()) {
  const entries: { name: Uint8Array; crc: number; size: number; raw: number; at: number; method: number }[] = [];
  const time = (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1), date = (Math.max(0, when.getFullYear() - 1980) << 9) | ((when.getMonth() + 1) << 5) | when.getDate();
  let at = 0;
  const put = async (b: Uint8Array | Blob) => { const n = b instanceof Blob ? b.size : b.length; if (at + n > MOST) throw new Error(TOO); await write(b); at += n; };
  const head = (e: (typeof entries)[0], central: boolean) => {
    const v = new DataView(new ArrayBuffer((central ? 46 : 30) + e.name.length)), o = central ? 2 : 0;
    v.setUint32(0, central ? 0x02014b50 : 0x04034b50, true); if (central) v.setUint16(4, 20, true);
    [20, 0x0800, e.method, time, date].forEach((x, i) => v.setUint16(4 + o + i * 2, x, true));
    [e.crc, e.size, e.raw].forEach((x, i) => v.setUint32(14 + o + i * 4, x, true)); v.setUint16(26 + o, e.name.length, true);
    if (central) v.setUint32(42, e.at, true);
    const u = new Uint8Array(v.buffer); u.set(e.name, central ? 46 : 30); return u;
  };
  return {
    /** `pack`: worth compressing (text); pictures and PDFs already are. */
    async add(name: string, data: Blob | Uint8Array | string, pack = false) {
      const b = typeof data === "string" ? new Blob([data]) : data instanceof Blob ? data : new Blob([data as BlobPart]);
      let crc = 0; for (let i = 0; i < b.size; i += 1 << 22) crc = crc32(new Uint8Array(await b.slice(i, i + (1 << 22)).arrayBuffer()), crc);
      const body = pack ? await through(b, new CompressionStream("deflate-raw")) : b, size = body instanceof Blob ? body.size : body.length;
      const e = { name: new TextEncoder().encode(name), crc, size, raw: b.size, at, method: pack ? 8 : 0 };
      if (e.raw > MOST || entries.length > 65000) throw new Error(TOO);
      await put(head(e, false)); await put(body); entries.push(e);
    },
    async end() {
      const from = at; for (const e of entries) await put(head(e, true));
      const v = new DataView(new ArrayBuffer(22)); v.setUint32(0, 0x06054b50, true); v.setUint16(8, entries.length, true); v.setUint16(10, entries.length, true); v.setUint32(12, at - from, true); v.setUint32(16, from, true);
      await put(new Uint8Array(v.buffer));
    },
  };
}

const BAD = () => new Error("This file is damaged and cannot be opened.");
/** The files inside, by name. Uncompressed ones stay where they are until they are read. */
export async function readZip(f: Blob) {
  const tail = new DataView(await f.slice(Math.max(0, f.size - 65557)).arrayBuffer());
  let i = tail.byteLength - 22; while (i >= 0 && tail.getUint32(i, true) !== 0x06054b50) i--;
  if (i < 0) throw BAD();
  const n = tail.getUint16(i + 10, true), size = tail.getUint32(i + 12, true), from = tail.getUint32(i + 16, true), v = new DataView(await f.slice(from, from + size).arrayBuffer());
  const files = new Map<string, { method: number; crc: number; size: number; raw: number; at: number }>();
  let p = 0;
  for (let k = 0; k < n; k++) {
    if (p + 46 > v.byteLength || v.getUint32(p, true) !== 0x02014b50) throw BAD();
    const len = v.getUint16(p + 28, true), name = new TextDecoder().decode(new Uint8Array(v.buffer, p + 46, len));
    files.set(name, { method: v.getUint16(p + 10, true), crc: v.getUint32(p + 16, true), size: v.getUint32(p + 20, true), raw: v.getUint32(p + 24, true), at: v.getUint32(p + 42, true) });
    p += 46 + len + v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
  }
  const blob = async (name: string): Promise<Blob> => {
    const e = files.get(name); if (!e || e.method !== 0 && e.method !== 8) throw BAD();
    const h = new DataView(await f.slice(e.at, e.at + 30).arrayBuffer()); if (h.byteLength < 30 || h.getUint32(0, true) !== 0x04034b50) throw BAD();
    const o = e.at + 30 + h.getUint16(26, true) + h.getUint16(28, true), b = f.slice(o, o + e.size);
    if (b.size !== e.size) throw BAD();
    return e.method ? new Blob([(await through(b, new DecompressionStream("deflate-raw")).catch(() => { throw BAD(); })) as BlobPart]) : b;
  };
  return {
    names: [...files.keys()], has: (name: string) => files.has(name), blob,
    async bytes(name: string) { const b = new Uint8Array(await (await blob(name)).arrayBuffer()); if (crc32(b) !== files.get(name)!.crc) throw BAD(); return b; },
    async json(name: string) { try { return JSON.parse(new TextDecoder().decode(await this.bytes(name))); } catch { throw BAD(); } },
  };
}
