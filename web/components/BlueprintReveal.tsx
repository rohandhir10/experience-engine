"use client";

import { useEffect, useRef, useState } from "react";

// Blueprint reveal: cursor paints a liquid mask that shows the adapted
// panel underneath the original. GPU-side ping-pong render targets keep
// the brush trail smooth; each frame the mask fades slightly so it
// never fully saturates — the metaphor stays live.
//
// Fallback path (slow connection or reduced-motion):
//  - prefers-reduced-motion → static split image, no animation
//  - effectiveType 2g/slow-2g → static image only, Three.js never loads
//  - WebGL unavailable → static image
//
// Props:
//  beforeSrc  original-language panel
//  afterSrc   adapted/redrawn panel
//  alt        accessible description of the before panel

const VERT = `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

// Brush pass: writes the cursor's soft circle into a mask RT.
// prev texture holds last frame's mask so the trail lingers.
const BRUSH_FRAG = `
varying vec2 vUv;
uniform sampler2D uPrev;
uniform vec2 uMouse;   // 0..1 UV space
uniform float uRadius;
uniform float uAspect;
uniform float uFade;
uniform bool uActive;

void main() {
  float prev = texture2D(uPrev, vUv).r * uFade;
  if (!uActive) { gl_FragColor = vec4(prev, 0.0, 0.0, 1.0); return; }
  vec2 d = vUv - uMouse;
  d.x *= uAspect;
  float dist = length(d);
  float brush = smoothstep(uRadius, uRadius * 0.3, dist);
  gl_FragColor = vec4(max(prev, brush), 0.0, 0.0, 1.0);
}
`;

// Composite pass: mix original + adapted using the mask.
const COMP_FRAG = `
varying vec2 vUv;
uniform sampler2D uOriginal;
uniform sampler2D uAdapted;
uniform sampler2D uMask;

void main() {
  vec4 orig = texture2D(uOriginal, vUv);
  vec4 adpt = texture2D(uAdapted, vUv);
  float mask = texture2D(uMask, vUv).r;
  gl_FragColor = mix(orig, adpt, mask);
}
`;

interface Props {
  beforeSrc: string;
  afterSrc: string;
  alt?: string;
  className?: string;
}

export function BlueprintReveal({ beforeSrc, afterSrc, alt = "Comic panel", className = "" }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef<{
    raf: number;
    mouse: { x: number; y: number };
    active: boolean;
    destroy: () => void;
  } | null>(null);

  const [ready, setReady] = useState(false);
  const [useWebGL, setUseWebGL] = useState(true);

  // Decide upfront whether to load Three.js at all.
  useEffect(() => {
    const conn = (navigator as unknown as { connection?: { effectiveType?: string; saveData?: boolean } }).connection;
    const slow = conn && (conn.saveData || conn.effectiveType === "slow-2g" || conn.effectiveType === "2g");
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (slow || reduced) { setUseWebGL(false); setReady(true); return; }

    let cancelled = false;

    async function init() {
      const canvas = canvasRef.current;
      const container = containerRef.current;
      if (!canvas || !container) return;

      // Test WebGL on a throwaway canvas — using the real canvas would
      // create a conflicting context and block Three.js from using it.
      const testCanvas = document.createElement("canvas");
      const testCtx = testCanvas.getContext("webgl") ?? testCanvas.getContext("webgl2");
      if (!testCtx) { setUseWebGL(false); setReady(true); return; }

      // Dynamic import keeps Three.js out of the initial JS bundle.
      const THREE = await import("three");
      if (cancelled) return;

      const W = container.clientWidth;
      const H = container.clientHeight;
      const aspect = W / H;

      const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      renderer.setSize(W, H);

      const scene = new THREE.Scene();
      const camera = new THREE.OrthographicCamera(-0.5, 0.5, 0.5, -0.5, 0, 1);

      // Load textures.
      const loader = new THREE.TextureLoader();
      const [texOrig, texAdpt] = await Promise.all([
        loader.loadAsync(beforeSrc),
        loader.loadAsync(afterSrc),
      ]);
      if (cancelled) { renderer.dispose(); return; }
      texOrig.minFilter = THREE.LinearFilter;
      texAdpt.minFilter = THREE.LinearFilter;

      // Ping-pong render targets for the mask trail.
      type RenderTargetOptions = ConstructorParameters<typeof THREE.WebGLRenderTarget>[2];
      const rtOpts: RenderTargetOptions = { minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, format: THREE.RedFormat };
      let rtA = new THREE.WebGLRenderTarget(W, H, rtOpts);
      let rtB = new THREE.WebGLRenderTarget(W, H, rtOpts);

      const plane = new THREE.PlaneGeometry(1, 1);

      // Brush material.
      const brushMat = new THREE.ShaderMaterial({
        vertexShader: VERT,
        fragmentShader: BRUSH_FRAG,
        uniforms: {
          uPrev: { value: rtA.texture },
          uMouse: { value: new THREE.Vector2(0.5, 0.5) },
          uRadius: { value: 0.1 },
          uAspect: { value: aspect },
          uFade: { value: 0.975 },
          uActive: { value: false },
        },
      });
      const brushMesh = new THREE.Mesh(plane, brushMat);
      const brushScene = new THREE.Scene();
      brushScene.add(brushMesh);

      // Composite material.
      const compMat = new THREE.ShaderMaterial({
        vertexShader: VERT,
        fragmentShader: COMP_FRAG,
        uniforms: {
          uOriginal: { value: texOrig },
          uAdapted: { value: texAdpt },
          uMask: { value: rtB.texture },
        },
      });
      scene.add(new THREE.Mesh(plane, compMat));

      const mouse = { x: 0.5, y: 0.5 };
      let isActive = false;

      function onMove(e: PointerEvent) {
        const rect = (e.target as HTMLCanvasElement).getBoundingClientRect();
        mouse.x = (e.clientX - rect.left) / rect.width;
        mouse.y = 1 - (e.clientY - rect.top) / rect.height;
        isActive = true;
      }
      function onLeave() { isActive = false; }

      canvas.addEventListener("pointermove", onMove);
      canvas.addEventListener("pointerleave", onLeave);

      // Touch: treat as a slow drag.
      canvas.addEventListener("touchmove", (e) => {
        e.preventDefault();
        const t = e.touches[0];
        const rect = (e.target as HTMLCanvasElement).getBoundingClientRect();
        mouse.x = (t.clientX - rect.left) / rect.width;
        mouse.y = 1 - (t.clientY - rect.top) / rect.height;
        isActive = true;
      }, { passive: false });
      canvas.addEventListener("touchend", () => { isActive = false; });

      // Resize.
      const resizeObserver = new ResizeObserver(() => {
        const nW = container.clientWidth;
        const nH = container.clientHeight;
        renderer.setSize(nW, nH);
        brushMat.uniforms.uAspect.value = nW / nH;
        rtA.dispose(); rtB.dispose();
        rtA = new THREE.WebGLRenderTarget(nW, nH, rtOpts);
        rtB = new THREE.WebGLRenderTarget(nW, nH, rtOpts);
      });
      resizeObserver.observe(container);

      setReady(true);

      function loop() {
        stateRef.current!.raf = requestAnimationFrame(loop);

        // Brush pass: write into rtB using rtA as prev.
        brushMat.uniforms.uPrev.value = rtA.texture;
        brushMat.uniforms.uMouse.value.set(mouse.x, mouse.y);
        brushMat.uniforms.uActive.value = isActive;
        renderer.setRenderTarget(rtB);
        renderer.render(brushScene, camera);

        // Composite pass: render to screen.
        compMat.uniforms.uMask.value = rtB.texture;
        renderer.setRenderTarget(null);
        renderer.render(scene, camera);

        // Swap ping-pong.
        [rtA, rtB] = [rtB, rtA];
      }

      stateRef.current = {
        raf: requestAnimationFrame(loop),
        mouse,
        active: isActive,
        destroy() {
          cancelAnimationFrame(stateRef.current!.raf);
          canvas.removeEventListener("pointermove", onMove);
          canvas.removeEventListener("pointerleave", onLeave);
          resizeObserver.disconnect();
          rtA.dispose(); rtB.dispose();
          texOrig.dispose(); texAdpt.dispose();
          renderer.dispose();
        },
      };
    }

    init().catch(() => { setUseWebGL(false); setReady(true); });

    return () => {
      cancelled = true;
      stateRef.current?.destroy();
      stateRef.current = null;
    };
  }, [beforeSrc, afterSrc]);

  return (
    <div
      ref={containerRef}
      className={`relative overflow-hidden rounded-2xl ${className}`}
      style={{ aspectRatio: "4/3" }}
    >
      {/* Fallback: static before image; CSS transition reveals after on hover */}
      {(!useWebGL || !ready) && (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={beforeSrc}
            alt={alt}
            className="absolute inset-0 h-full w-full object-cover"
          />
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={afterSrc}
            alt={`${alt} — adapted`}
            className="absolute inset-0 h-full w-full object-cover opacity-0 transition-opacity duration-700 hover:opacity-100"
          />
          <StaticHint />
        </>
      )}

      {/* WebGL canvas — hidden until shaders are compiled + textures loaded */}
      {useWebGL && (
        <canvas
          ref={canvasRef}
          className={`h-full w-full cursor-crosshair transition-opacity duration-500 ${ready ? "opacity-100" : "opacity-0"}`}
          aria-label={alt}
        />
      )}

      {/* Hint label */}
      {useWebGL && ready && (
        <div className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 select-none rounded-full bg-black/50 px-3 py-1 text-[11px] text-white/80 backdrop-blur-sm">
          Move cursor to reveal
        </div>
      )}
    </div>
  );
}

function StaticHint() {
  return (
    <div className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 select-none rounded-full bg-black/50 px-3 py-1 text-[11px] text-white/80 backdrop-blur-sm">
      Hover to reveal
    </div>
  );
}
