import type { Zone } from "./kashida";

export type Letter = { family: string; ar: string; p: number; final?: boolean };
export type Reason = { ok: boolean; text: string; source: string };
export type Site = {
  id: string; line: number; body: string; order: number; x: number; top: number; bot: number;
  zone: Zone; x0: number; x1: number; after: string[]; existing: number;
  thickness: number; manual: boolean; extra: boolean; word: number; clearance: number;
  score: number; limit: number; level: string; forbidden: boolean; locked?: boolean; confidence: number; uncertain: boolean;
  geometry: number; is_join: number; reasons: Reason[]; right: Letter; left: Letter; letters_known: boolean;
};
export type Gap = { id: string; line: number; width: number; x: number; y: number; kind: "word" | "inner"; why: string };
export type Piece = { id: string; line: number; body?: string; kind: string; x: number; y: number; w: number; h: number };
export type Mark = Piece & { piece: string; ride: string | null; t: number };
export type Body = { id: string; sites: string[]; pieces: { id: string; after: string[] }[]; gap: string | null; x: number; w: number; word: number };
export type Line = { id: number; a: number; b: number; bodies: Body[]; text_confidence: number | null };
export type Model = {
  kind: "traced" | "vector"; width: number; height: number; ppi: number; nib: number; width_in: number; height_in: number;
  lines: Line[]; pieces: Piece[]; sites: Site[]; gaps: Gap[]; marks: Mark[];
  placed: { site: string | null; text: string }[];
  rejected: { x: number; y: number; reason: string; text: string }[]; warnings: string[];
  ink: { x0: number; x1: number; y0: number; y1: number }; paper: number[]; tilt: number;
  traced: { mean: number; p99: number; max: number; nodes: number; outlines: number; roughness: number; threshold: number; sheet: boolean; ornaments: number } | null;
  hand: { own_long_joins: number; thickness: number | null; curve: number; measured: number; law: [number, number] };
};
export type EditState = { sites: Record<string, number>; gaps: Record<string, number>; marks: Record<string, number>; sag: Record<string, number> };
export type Plan = {
  key: string; label: string; note: string; state: EditState; added: number; need: number; feasible: boolean; max_added: number;
  lines: { line: number; added: number; need: number; capacity: number; kashidas: number }[];
};
export type Part = { x: number; y: number; d: string; piece?: string | null; site?: string; edge?: number; left?: boolean; inside?: string };
export type Outline = { contours: { closed: boolean; parts: Part[] }[]; fill: string | null; stroke: string | null; stroke_width: number; evenodd: boolean; fill_opacity: number; stroke_opacity: number };
export type Assets = { shapes: Outline[] };
export type Analysis = { model: Model; plans: Plan[]; target_width_in: number; assets: Assets };
export type Meta = { id: string; name: string; format: string; kind: string; width: number; height: number; dpi: number | null; width_in: number | null; sha256: string; notes: string[]; pages: { w: number; h: number; width_in: number | null }[] };
export type Preprocess = { background_removal: boolean; contrast: number; threshold: number | null; denoise: number; isolate_strokes: boolean };
export type Tracing = { smooth: number; close_gaps: boolean; pure_black: boolean; extrema: boolean };
export type Area = [number, number, number, number];
export type Settings = { page: number; area: Area | null; rotate: number; trace: Tracing; width_in: number; target_width_in: number; preprocess: Preprocess; lines: number; text: string; manual: { x: number; y: number }[]; gap_kinds: Record<string, "word" | "inner">; others?: Area[] };
