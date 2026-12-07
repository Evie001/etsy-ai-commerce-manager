"use client";

/** Home's proof desk: the pictures waiting for the owner, as photo prints lying on the board.
 *  The print on top is today's task; the ones beneath are up next. Pointing at a task lifts its print; the light follows
 *  the pointer and sweeps a soft sheen across the glossy paper. Decorative only: the same pictures and actions are plain HTML
 *  next to it (the canvas is hidden from assistive technology).
 *
 *  Rendering is on demand: nothing is drawn while the desk is still, so it costs nothing when idle. Textures and geometry
 *  are made here, owned here and released on unmount. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { ContactShadows, Environment, Lightformer } from "@react-three/drei";
import * as THREE from "three";

/** A print on the desk: a picture, or (with no picture yet) a blank proof that names what it is for. */
export type Proof = { key: string; url?: string; cover?: { title: string; note: string } };
export type Pointer = { x: number; y: number; inside: boolean };

const LONG = 0.72; // the longest side of a print, in metres
const CURL = 0.045; // how far the loose corner lifts
const GAP = 0.006; // paper thickness between stacked prints, more than the slight cup of a print beneath
// Where each print rests: [x, z, turn]. The top print sits square to the viewer; the queue fans out beneath it.
const REST: [number, number, number][] = [[0, 0.02, -0.03], [0.15, -0.06, 0.07], [-0.15, -0.09, -0.09]];

/** A photo print: the picture on white paper with a border, the bottom border a little deeper, like a real proof. */
function printTexture(img: HTMLImageElement | HTMLCanvasElement): { tex: THREE.CanvasTexture; w: number; h: number } {
  const iw = "naturalWidth" in img ? img.naturalWidth : img.width, ih = "naturalHeight" in img ? img.naturalHeight : img.height;
  const ar = Math.min(1.6, Math.max(0.62, iw / ih));
  const W = ar >= 1 ? 1280 : Math.round(1280 * ar), H = ar >= 1 ? Math.round(1280 / ar) : 1280;
  const pad = Math.round(Math.min(W, H) * 0.055), foot = Math.round(pad * 1.9);
  const c = document.createElement("canvas");
  c.width = W + pad * 2;
  c.height = H + pad + foot;
  const g = c.getContext("2d")!;
  g.fillStyle = "#f7f6f1";
  g.fillRect(0, 0, c.width, c.height);
  g.drawImage(img, pad, pad, W, H);
  // A hairline where the emulsion meets the paper.
  g.strokeStyle = "rgba(28,36,48,0.08)";
  g.lineWidth = 2;
  g.strokeRect(pad, pad, W, H);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  const s = LONG / Math.max(c.width, c.height);
  return { tex, w: c.width * s, h: c.height * s };
}

/** A blank proof: the picture area left unprinted, crop marks at its corners, and what the print is for, set in the app's
 *  own type. Shown where a product has no picture yet, so the desk is never empty and never pretends. */
function coverCanvas({ title, note }: { title: string; note: string }): HTMLCanvasElement {
  const W = 960, H = 1200, c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d")!;
  const fam = getComputedStyle(document.body).fontFamily || "sans-serif";
  g.fillStyle = "#eeede6";
  g.fillRect(0, 0, W, H);
  // Crop marks: where the picture will be trimmed.
  g.strokeStyle = "rgba(28,36,48,0.42)";
  g.lineWidth = 3;
  const m = 70, l = 64;
  for (const [x, y, dx, dy] of [[m, m, 1, 1], [W - m, m, -1, 1], [m, H - m, 1, -1], [W - m, H - m, -1, -1]]) {
    g.beginPath(); g.moveTo(x, y + dy * l); g.lineTo(x, y); g.lineTo(x + dx * l, y); g.stroke();
  }
  g.textBaseline = "alphabetic";
  if (!title) return c; // a proof beneath the stack: only its crop marks show
  // The title, wrapped to the sheet, heaviest weight: the proof says what it is for.
  g.fillStyle = "#1c2430";
  g.font = `800 92px ${fam}`;
  const words = title.split(/\s+/), lines: string[] = [];
  let line = "";
  for (const w of words) {
    const t = line ? `${line} ${w}` : w;
    if (g.measureText(t).width > W - 240 && line) { lines.push(line); line = w; } else line = t;
  }
  if (line) lines.push(line);
  const shown = lines.slice(0, 3), last = H - 170;
  shown.forEach((t, i) => g.fillText(t, 120, last - (shown.length - 1 - i) * 100));
  g.fillStyle = "#56616b";
  g.font = `600 40px ${fam}`;
  g.fillText(note, 124, last - (shown.length - 1) * 100 - 112);
  return c;
}

/** Fine paper fibre as a normal map: invisible head-on, visible when the light rakes across it. */
function fibre(): THREE.DataTexture {
  const n = 128, d = new Uint8Array(n * n * 4);
  for (let i = 0; i < n * n; i++) {
    d[i * 4] = 128 + (Math.random() - 0.5) * 34;
    d[i * 4 + 1] = 128 + (Math.random() - 0.5) * 34;
    d[i * 4 + 2] = 255;
    d[i * 4 + 3] = 255;
  }
  const t = new THREE.DataTexture(d, n, n);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(9, 9);
  t.needsUpdate = true;
  return t;
}

/** A sheet that is not perfectly flat: a slight cup across its width and one loose corner. */
function paperGeometry(w: number, h: number, corner: number): THREE.PlaneGeometry {
  const geo = new THREE.PlaneGeometry(w, h, 40, 40);
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const u = p.getX(i) / w + 0.5, v = p.getY(i) / h + 0.5;
    const cu = corner > 0 ? u : 1 - u;
    const lift = corner === 0 ? 0 : Math.pow(THREE.MathUtils.smoothstep(cu, 0.62, 1) * THREE.MathUtils.smoothstep(1 - v, 0.6, 1), 1.7);
    p.setZ(i, (corner === 0 ? 0.0015 : 0.004) * (2 * u - 1) ** 2 + CURL * lift);
  }
  geo.computeVertexNormals();
  return geo;
}

type Sheet = { key: string; tex: THREE.CanvasTexture; geo: THREE.PlaneGeometry };

function Prints({ proofs, focus, pointer, still, onReady, onFail }: {
  proofs: Proof[]; focus: number | null; pointer: React.RefObject<Pointer>; still: boolean; onReady: () => void; onFail: () => void;
}) {
  const [sheets, setSheets] = useState<Sheet[]>([]);
  const invalidate = useThree((s) => s.invalidate);
  const groups = useRef<(THREE.Group | null)[]>([]);
  const desk = useRef<THREE.Group>(null);
  const key = useRef<THREE.DirectionalLight>(null);
  const normal = useMemo(() => fibre(), []);
  const ids = proofs.map((p) => p.key + (p.url ?? p.cover?.title)).join("|");

  // Load every picture, compose its print, keep the order. The top print failing means no desk at all.
  useEffect(() => {
    let live = true;
    const made: Sheet[] = [];
    Promise.all(proofs.map((p, i) => new Promise<Sheet | null>((ok) => {
      if (!p.url) {
        if (!p.cover) { ok(null); return; }
        const { tex, w, h } = printTexture(coverCanvas(p.cover));
        const s = { key: p.key, tex, geo: paperGeometry(w, h, i === 0 ? 1 : 0) };
        made.push(s);
        ok(s);
        return;
      }
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        const { tex, w, h } = printTexture(img);
        // Only the top print has a loose corner; the ones beneath are held flat by it.
        const s = { key: p.key, tex, geo: paperGeometry(w, h, i === 0 ? 1 : 0) };
        made.push(s);
        ok(s);
      };
      img.onerror = () => ok(null);
      img.src = p.url;
    }))).then((r) => {
      if (!live) return;
      if (!r[0]) { onFail(); return; }
      setSheets(r.filter((s): s is Sheet => !!s));
      onReady();
      invalidate();
    });
    return () => {
      live = false;
      made.forEach((s) => { s.tex.dispose(); s.geo.dispose(); });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload only when the pictures themselves change
  }, [ids]);
  useEffect(() => () => normal.dispose(), [normal]);
  useEffect(() => { invalidate(); }, [focus, still, invalidate]);

  // Damped motion towards the targets; keeps asking for frames only until everything has settled.
  useFrame((_, dt) => {
    const k = still ? 1 : 1 - Math.exp(-Math.min(dt, 0.05) * 7);
    let moving = false;
    const step = (o: { x: number; y: number; z: number }, x: number, y: number, z: number) => {
      const dx = x - o.x, dy = y - o.y, dz = z - o.z;
      o.x += dx * k; o.y += dy * k; o.z += dz * k;
      if (Math.abs(dx) + Math.abs(dy) + Math.abs(dz) > 1e-4) moving = true;
    };
    const pt = pointer.current, px = still || !pt.inside ? 0 : pt.x, py = still || !pt.inside ? 0 : pt.y;
    sheets.forEach((_, i) => {
      const g = groups.current[i];
      if (!g) return;
      const [x, z, turn] = REST[i];
      const up = focus === i;
      // A focused print is picked up: it rises, squares to the viewer and, if it was beneath, comes out of the stack towards
      // the viewer (never sideways, so it stays inside the frame).
      step(g.position, x * (up && i > 0 ? 0.35 : 1), (sheets.length - i) * GAP + (up ? 0.12 : 0), z + (up ? (i > 0 ? 0.16 : 0.07) : 0));
      step(g.rotation, -Math.PI / 2 + (up ? -0.08 : 0), 0, turn * (up ? 0.25 : 1));
    });
    if (desk.current) step(desk.current.rotation, py * 0.045, 0, -px * 0.03);
    if (key.current) step(key.current.position, -1.4 + px * 1.8, 2.6, 1.2 - py * 1.4);
    if (moving) invalidate();
  });

  return (
    <>
      <directionalLight ref={key} position={[-1.4, 2.6, 1.2]} intensity={2} />
      <group ref={desk}>
        {sheets.map((s, i) => (
          <group key={s.key} ref={(g) => { groups.current[i] = g; }} position={[REST[i][0], (sheets.length - i) * GAP, REST[i][1]]} rotation={[-Math.PI / 2, 0, REST[i][2]]}>
            {/* Glossy photo paper: a clear coat over a matte base, so the sheen moves with the light. */}
            <mesh geometry={s.geo}>
              <meshPhysicalMaterial map={s.tex} normalMap={normal} normalScale={[0.22, 0.22]} roughness={0.6} clearcoat={0.8} clearcoatRoughness={0.2} />
            </mesh>
            <mesh geometry={s.geo}><meshStandardMaterial color="#efeee8" roughness={0.9} side={THREE.BackSide} /></mesh>
          </group>
        ))}
      </group>
    </>
  );
}

/** Pointer moves are kept in a ref, outside React; each one asks the on-demand canvas for the next frame. */
function Follow({ surface }: { surface: React.RefObject<HTMLElement | null> }) {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    const el = surface.current;
    if (!el) return;
    const kick = () => invalidate();
    el.addEventListener("desk-move", kick);
    return () => el.removeEventListener("desk-move", kick);
  }, [surface, invalidate]);
  return null;
}

/** Keeps the canvas honest about lost graphics memory (sleep, driver reset): the HTML picture takes over. */
function Watch({ onFail }: { onFail: () => void }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    const el = gl.domElement;
    const lost = (e: Event) => { e.preventDefault(); onFail(); };
    el.addEventListener("webglcontextlost", lost);
    return () => el.removeEventListener("webglcontextlost", lost);
  }, [gl, onFail]);
  return null;
}

export default function ProofDesk({ proofs, focus, pointer, surface, still, shadow, shadowOpacity = 0.6, onReady, onFail }: {
  proofs: Proof[]; focus: number | null; pointer: React.RefObject<Pointer>; surface: React.RefObject<HTMLElement | null>; still: boolean; shadow: string; shadowOpacity?: number;
  onReady: () => void; onFail: () => void;
}) {
  return (
    <Canvas aria-hidden frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 30, position: [0, 1.4, 0.96], near: 0.05, far: 12 }}
      gl={{ alpha: true, antialias: true, toneMapping: THREE.NeutralToneMapping, powerPreference: "low-power" }}
      onCreated={({ camera }) => camera.lookAt(0, 0, 0.05)}>
      {/* A window to the upper left and a pale wall to the right: generated here, nothing is downloaded. */}
      <Environment resolution={64} frames={1}>
        <Lightformer intensity={3.1} position={[-3, 3.5, 2]} scale={[4, 2.5, 1]} form="rect" />
        <Lightformer intensity={0.7} position={[3, 2, 0]} scale={[3, 3, 1]} form="rect" />
        <Lightformer intensity={0.35} position={[0, 5, 0]} rotation={[Math.PI / 2, 0, 0]} scale={[8, 8, 1]} form="circle" />
        {/* A long, narrow strip light: the band of sheen that travels across the gloss as the light follows the pointer. */}
        <Lightformer intensity={5} position={[-0.4, 2.4, 1.8]} rotation={[-0.9, 0, 0]} scale={[4, 0.22, 1]} form="rect" />
      </Environment>
      <ambientLight intensity={0.12} />
      <Prints proofs={proofs} focus={focus} pointer={pointer} still={still} onReady={onReady} onFail={onFail} />
      {/* The prints rest on the page itself: the shadow is drawn onto the board colour behind a transparent canvas. */}
      <ContactShadows position={[0, -0.001, 0]} scale={2.6} resolution={512} blur={2.2} far={0.35} opacity={shadowOpacity} color={shadow} frames={Infinity} />
      <Watch onFail={onFail} />
      {!still && <Follow surface={surface} />}
    </Canvas>
  );
}
