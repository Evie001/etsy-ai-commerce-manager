"use client";

/** The mockup bench's 3D scene: the product's own artwork on paper, a stack, a tablet or a frame, lying on a desk.
 *  It redraws only while something changes (frameloop "demand"), uses no network lighting files, and keeps colours
 *  close to the artwork (neutral tone mapping). Loaded only on the mockup page. */
import { forwardRef, Suspense, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import { Canvas, useThree } from "@react-three/fiber";
import { CameraControls, Environment, Lightformer, RoundedBox, useTexture, ContactShadows } from "@react-three/drei";
import * as THREE from "three";

export type BenchObject = "sheet" | "stack" | "tablet" | "frame";
export type BenchShot = "main" | "lifestyle" | "closeup";
export type BenchHandle = { snapshot: (width: number, height: number) => Promise<Blob> };

const PAPER = "#f8f7f2";

/** Fits the artwork inside a box of at most `max` on its longest side, keeping its proportions. */
function fit(img: { width: number; height: number } | undefined, max: number): [number, number] {
  const w = img?.width || 3, h = img?.height || 4;
  return w >= h ? [max, (max * h) / w] : [(max * w) / h, max];
}

function Art({ url, object, onReady }: { url: string; object: BenchObject; onReady: () => void }) {
  const tex = useTexture(url, (t) => {
    const x = Array.isArray(t) ? t[0] : t;
    x.colorSpace = THREE.SRGBColorSpace;
    x.anisotropy = 8;
  });
  const img = tex.image as HTMLImageElement | undefined;
  useEffect(onReady, [tex, onReady]);
  const [w, h] = fit(img, object === "tablet" ? 0.78 : object === "frame" ? 0.74 : 1);
  const face = useMemo(() => new THREE.MeshStandardMaterial({ map: tex, roughness: 0.82, metalness: 0 }), [tex]);
  const paper = useMemo(() => new THREE.MeshStandardMaterial({ color: PAPER, roughness: 0.9 }), []);
  // Box faces: +x, -x, +y, -y, +z, -z. Lying flat, +z points up at the camera and carries the artwork.
  const sheetMats = useMemo(() => [paper, paper, paper, paper, face, paper], [paper, face]);
  const flat = [-Math.PI / 2, 0, 0] as const;

  if (object === "tablet") {
    const bw = w + 0.09, bh = h + 0.09;
    return (
      <group rotation={flat}>
        <RoundedBox args={[bw, bh, 0.03]} radius={0.035} smoothness={4} castShadow receiveShadow position={[0, 0, 0.015]}>
          <meshStandardMaterial color="#1d2126" roughness={0.45} metalness={0.2} />
        </RoundedBox>
        <mesh position={[0, 0, 0.0305]}>
          <planeGeometry args={[w, h]} />
          <meshStandardMaterial map={tex} emissiveMap={tex} emissive="#ffffff" emissiveIntensity={0.55} roughness={0.25} />
        </mesh>
      </group>
    );
  }
  if (object === "frame") {
    const mat = 0.08, rail = 0.045;
    return (
      <group rotation={flat}>
        <RoundedBox args={[w + 2 * (mat + rail), h + 2 * (mat + rail), 0.035]} radius={0.006} smoothness={2} castShadow receiveShadow position={[0, 0, 0.0175]}>
          <meshPhysicalMaterial color="#231e1a" roughness={0.42} clearcoat={0.35} clearcoatRoughness={0.35} /> {/* satin-finished dark wood, not plastic */}
        </RoundedBox>
        <mesh position={[0, 0, 0.0352]} receiveShadow><planeGeometry args={[w + 2 * mat, h + 2 * mat]} /><meshStandardMaterial color="#fbfaf6" roughness={0.95} /></mesh>
        <mesh position={[0, 0, 0.0356]}><planeGeometry args={[w, h]} /><primitive object={face} attach="material" /></mesh>
      </group>
    );
  }
  const t = 0.004;
  return (
    <group rotation={flat}>
      {object === "stack" && <>
        <mesh position={[0.05, -0.035, t / 2]} rotation={[0, 0, -0.07]} castShadow receiveShadow material={paper}><boxGeometry args={[w, h, t]} /></mesh>
        <mesh position={[-0.03, 0.02, t * 1.5]} rotation={[0, 0, 0.045]} castShadow receiveShadow material={paper}><boxGeometry args={[w, h, t]} /></mesh>
      </>}
      <mesh position={[0, 0, object === "stack" ? t * 2.5 : t / 2]} castShadow receiveShadow material={sheetMats}><boxGeometry args={[w, h, t]} /></mesh>
    </group>
  );
}

/** Where the camera stands for each picture Etsy shows. Distances are in metres around a ~1 m object. */
const SHOTS: Record<BenchShot, { eye: [number, number, number]; at: [number, number, number] }> = {
  main: { eye: [0, 2.15, 0.38], at: [0, 0, 0.02] }, // far enough that a portrait frame and its shadow sit inside the 4:3 picture
  lifestyle: { eye: [0.95, 0.85, 1.05], at: [0.02, 0, 0] },
  closeup: { eye: [0.32, 0.42, 0.34], at: [0.16, 0, -0.12] },
};

function Rig({ shot, still }: { shot: BenchShot; still: boolean }) {
  const ref = useRef<CameraControls>(null);
  useEffect(() => {
    const s = SHOTS[shot];
    ref.current?.setLookAt(...s.eye, ...s.at, !still);
  }, [shot, still]);
  // Turning is allowed a little so the owner can adjust the angle; zoom stays sensible.
  return <CameraControls ref={ref} makeDefault minDistance={0.35} maxDistance={2.6} maxPolarAngle={Math.PI * 0.46} />;
}

const Snapshot = forwardRef<BenchHandle>(function Snapshot(_, ref) {
  const { gl, scene, camera, invalidate } = useThree();
  useImperativeHandle(ref, () => ({
    snapshot: async (width, height) => {
      const cam = camera as THREE.PerspectiveCamera;
      const ratio = gl.getPixelRatio(), size = gl.getSize(new THREE.Vector2()), aspect = cam.aspect;
      gl.setPixelRatio(1);
      gl.setSize(width, height, false);
      cam.aspect = width / height;
      cam.updateProjectionMatrix();
      gl.render(scene, cam);
      try {
        return await new Promise<Blob>((ok, fail) => gl.domElement.toBlob((b) => (b ? ok(b) : fail(new Error("The picture could not be made"))), "image/jpeg", 0.92));
      } finally {
        gl.setPixelRatio(ratio);
        gl.setSize(size.x, size.y, false);
        cam.aspect = aspect;
        cam.updateProjectionMatrix();
        invalidate();
      }
    },
  }), [gl, scene, camera, invalidate]);
  return null;
});

export const BenchScene = forwardRef<BenchHandle, { url: string; object: BenchObject; shot: BenchShot; backdrop: string; still: boolean; onReady: () => void; label: string }>(
  function BenchScene({ url, object, shot, backdrop, still, onReady, label }, ref) {
    return (
      <Canvas role="img" aria-label={label} frameloop="demand" shadows dpr={[1, 2]} camera={{ fov: 32, position: SHOTS.main.eye, near: 0.05, far: 20 }}
        gl={{ preserveDrawingBuffer: true, antialias: true, toneMapping: THREE.NeutralToneMapping }}>
        <color attach="background" args={[backdrop]} />
        <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[12, 12]} /><meshStandardMaterial color={backdrop} roughness={0.95} /></mesh>
        {/* A soft window light from the upper left, a fill from the right, and the key light that casts the shadow. */}
        <Environment resolution={128} frames={1}>
          <Lightformer intensity={2.2} position={[-3, 4, 2]} scale={[4, 3, 1]} form="rect" />
          <Lightformer intensity={0.9} position={[3, 2, -1]} scale={[3, 2, 1]} form="rect" />
          <Lightformer intensity={0.5} position={[0, 5, 0]} rotation={[Math.PI / 2, 0, 0]} scale={[6, 6, 1]} form="circle" />
        </Environment>
        <ambientLight intensity={0.15} />
        <directionalLight position={[-1.6, 3, 1.4]} intensity={1.35} castShadow shadow-mapSize={[2048, 2048]} shadow-radius={6} shadow-bias={-0.0004}
          shadow-camera-left={-1.2} shadow-camera-right={1.2} shadow-camera-top={1.2} shadow-camera-bottom={-1.2} />
        {/* A soft contact shadow under the object, so it rests on the desk rather than hovering over it. */}
        <ContactShadows position={[0, 0.0015, 0]} scale={3} resolution={512} blur={2.4} far={0.45} opacity={0.42} frames={Infinity} />
        <Suspense fallback={null}><Art key={url + object} url={url} object={object} onReady={onReady} /></Suspense>
        <Rig shot={shot} still={still} />
        <Snapshot ref={ref} />
      </Canvas>
    );
  },
);
