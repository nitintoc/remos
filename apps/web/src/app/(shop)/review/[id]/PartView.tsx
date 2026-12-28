"use client";

// The picture of the part (SPEC 11.4 "Review a decision", decision 0025): the triangles the CAD
// reader made from the request's STEP file, with the holes the CAD analyzer found marked in
// magenta. three.js loads only on this screen. It draws only when something changes, so nothing
// moves by itself (reduced motion) and nothing runs while the page is hidden.
import { useEffect, useRef, useState } from "react";
import type { PartHole, PartView as PartData } from "@/lib/api";
import { messages } from "@/lib/i18n";

const BODY = 0x8a8a94;
const HOLE = 0xdb0094;
const PICKED = 0xff6ccb;

type Scene = { pick: (row: number | null) => void; dispose: () => void };

/** Splits the triangles into groups: the body, then each hole row's ranges, in order. */
function groups(total: number, holes: PartHole[]): { start: number; count: number; row: number | null }[] {
  const marked = holes.flatMap((h, row) => h.ranges.map(([start, count]) => ({ start, count, row })))
    .sort((a, b) => a.start - b.start);
  const out: { start: number; count: number; row: number | null }[] = [];
  let at = 0;
  for (const m of marked) {
    if (m.start > at) out.push({ start: at, count: m.start - at, row: null });
    out.push(m);
    at = m.start + m.count;
  }
  if (at < total) out.push({ start: at, count: total - at, row: null });
  return out;
}

/** Draws into a canvas of its own inside `box`, so a drawing being thrown away (React may start an
 * effect twice) never touches the one that stays. */
async function draw(box: HTMLElement, part: PartData, label: string): Promise<Scene> {
  const THREE = await import("three");
  const { OrbitControls } = await import("three/examples/jsm/controls/OrbitControls.js");
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", label);
  canvas.dataset.testid = "part-canvas";
  canvas.style.cssText = "width:100%;height:100%;display:block;touch-action:none";
  box.replaceChildren(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(part.positions), 3));
  geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(part.index), 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  const centre = new THREE.Vector3();
  geometry.boundingBox?.getCenter(centre);
  geometry.translate(-centre.x, -centre.y, -centre.z);
  geometry.computeBoundingSphere();
  const radius = geometry.boundingSphere?.radius || 1;

  const material = (color: number) =>
    new THREE.MeshStandardMaterial({ color, metalness: 0.2, roughness: 0.6, flatShading: true, side: THREE.DoubleSide });
  // 0: the body; 1 + row: each hole row, so one row can be picked.
  const materials = [material(BODY), ...part.holes.map(() => material(HOLE))];
  for (const g of groups(part.index.length, part.holes)) geometry.addGroup(g.start, g.count, g.row === null ? 0 : 1 + g.row);

  const scene = new THREE.Scene();
  scene.add(new THREE.Mesh(geometry, materials));
  scene.add(new THREE.AmbientLight(0xffffff, 1.2));
  const camera = new THREE.PerspectiveCamera(35, 1, radius / 100, radius * 100);
  const light = new THREE.DirectionalLight(0xffffff, 2.2);
  light.position.set(1, 1, 2);
  camera.add(light);
  scene.add(camera);
  camera.position.set(radius * 1.6, -radius * 2.2, radius * 1.8);
  camera.up.set(0, 0, 1);
  camera.lookAt(0, 0, 0);

  const controls = new OrbitControls(camera, canvas);
  const render = () => renderer.render(scene, camera);
  controls.addEventListener("change", render);

  const resize = () => {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    render();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  resize();

  return {
    pick(row) {
      materials.slice(1).forEach((m, i) => m.color.setHex(row === i ? PICKED : HOLE));
      render();
    },
    dispose() {
      observer.disconnect();
      controls.dispose();
      geometry.dispose();
      materials.forEach((m) => m.dispose());
      renderer.dispose();
      canvas.remove();
    },
  };
}

export function PartView({ part }: { part: PartData }) {
  const t = messages().review;
  const box = useRef<HTMLDivElement>(null);
  const scene = useRef<Scene | null>(null);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState<number | null>(null);

  useEffect(() => {
    let gone = false;
    if (!box.current) return;
    draw(box.current, part, t.partLabel).then(
      (s) => { if (gone) s.dispose(); else scene.current = s; },
      () => { if (!gone) setFailed(true); },  // no WebGL here
    );
    return () => { gone = true; scene.current?.dispose(); scene.current = null; };
  }, [part, t.partLabel]);

  useEffect(() => { scene.current?.pick(picked); }, [picked]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {failed ? (
        <p role="status" className="quiet" style={{ margin: 0 }}>{t.noWebgl}</p>
      ) : (
        <>
          <div ref={box} style={{ width: "100%", height: 340, borderRadius: 10, overflow: "hidden", background: "#0b0b0d" }} />
          <p className="quiet" style={{ margin: 0, fontSize: 14 }}>{t.partHint}</p>
        </>
      )}
      <h3 style={{ margin: 0, fontSize: 18 }}>{t.holes}</h3>
      {part.holes.length === 0 ? <p className="quiet" style={{ margin: 0 }}>{t.noHoles}</p> : (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }} role="group" aria-label={t.showHole}>
          {part.holes.map((h, i) => (
            <button key={i} type="button" className="chip" aria-pressed={picked === i}
              onClick={() => setPicked((p) => (p === i ? null : i))}>
              {t.hole(h.diameter_mm, h.depth_mm, h.through, h.count)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
