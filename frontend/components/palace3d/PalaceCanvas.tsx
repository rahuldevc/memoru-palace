"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { KeyboardControls, type KeyboardControlsEntry } from "@react-three/drei";
import { memo, Suspense, useEffect, useMemo, useRef, useState } from "react";
import type { PalaceRoom, PalaceRoomSource } from "@/lib/api";
import { PALACE_EYE_HEIGHT } from "./camera";
import { isPalaceNavigating, markPalaceInteraction } from "./interaction";
import { PalaceWorld } from "./PalaceWorld";

export type Movement = "forward" | "back" | "left" | "right" | "sprint";

const PROTOTYPE_MAX_FPS = 30;
// Roughly half a 120Hz refresh: wide enough to accept a tick that arrives a touch
// early, narrow enough never to admit two ticks inside one interval.
const FRAME_TOLERANCE_MS = 4;
// The ladder tops out at 1.0, not the device pixel ratio: this is a deliberate
// quality ceiling for the prototype, so a HiDPI display renders at CSS-pixel
// resolution rather than 4x the fragments. Raise QUALITY_DPR[0] to trade it back.
const QUALITY_DPR = [1, 0.85, 0.7] as const;
/** Keys that drive the camera; matches the KeyboardControls map below. */
const MOVEMENT_CODES = new Set([
  "KeyW", "KeyA", "KeyS", "KeyD",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "ShiftLeft", "ShiftRight",
]);

/** Cost of the last rendered frame, measured by the scheduler and read by the DPR controller. */
const frameCost = { ms: 0 };

/**
 * Owns the render loop outright and paces it from requestAnimationFrame.
 *
 * The canvas runs `frameloop="never"` so this is the only loop: `advance` renders
 * synchronously here. Two earlier arrangements both produced visible judder --
 * a setInterval timer drifts against vsync, and gating R3F's own demand loop with
 * `invalidate()` left two independent rAF loops beating against each other, which
 * turned a 33ms cadence into alternating 33/50ms frames. Driving the render
 * directly removes the second loop, and it makes the frame-cost measurement below
 * real: `invalidate()` only sets a dirty flag, so timing around it measured nothing.
 *
 * While the visitor is navigating the cap is lifted entirely, because pointer-lock
 * mouse deltas arrive far faster than 30Hz and sampling them at the cap is what
 * makes a fast turn look stepped.
 */
function PrototypeFrameScheduler() {
  const advance = useThree((state) => state.advance);

  useEffect(() => {
    const idleInterval = 1000 / PROTOTYPE_MAX_FPS;
    let handle = 0;
    let previous = performance.now();
    // Under frameloop="never" R3F derives delta as `timestamp - clock.elapsedTime`
    // and stores the timestamp back onto the clock, so it must be given SECONDS.
    // Passing raw millisecond rAF timestamps made every delta-driven animation run
    // about 17x too fast. Counting from loop start also keeps the very first delta
    // near zero instead of jumping by the whole page lifetime.
    const originMs = performance.now();

    const tick = (now: number) => {
      handle = window.requestAnimationFrame(tick);
      if (!isPalaceNavigating(now)) {
        // The tolerance must cover most of a display frame. A rAF tick landing a
        // hair under the interval has to be accepted, because the next one is a
        // whole refresh period later: rejecting it yields alternating 33/50ms
        // gaps on a 60Hz panel, which is exactly the judder the cap should avoid.
        if (now - previous < idleInterval - FRAME_TOLERANCE_MS) return;
      }
      previous = now;

      const startedAt = performance.now();
      advance((now - originMs) / 1000);
      frameCost.ms = performance.now() - startedAt;
    };

    handle = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(handle);
  }, [advance]);

  return null;
}

/**
 * Marks the visitor as navigating while they drive the camera.
 *
 * Mouse-look only counts while the pointer is locked, so ordinary cursor movement
 * over the page does not hold the renderer at full rate.
 */
function NavigationActivityWatcher() {
  useEffect(() => {
    const onPointerLockChange = () => {
      if (document.pointerLockElement) markPalaceInteraction();
    };
    const onMouseMove = () => {
      if (document.pointerLockElement) markPalaceInteraction();
    };
    const onKey = (event: KeyboardEvent) => {
      if (MOVEMENT_CODES.has(event.code)) markPalaceInteraction();
    };

    document.addEventListener("pointerlockchange", onPointerLockChange);
    window.addEventListener("mousemove", onMouseMove, { passive: true });
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKey);
    // A keyup that happens while the window is unfocused never arrives, which
    // leaves KeyboardControls walking on. Release everything on blur.
    const onBlur = () => {
      MOVEMENT_CODES.forEach((code) => window.dispatchEvent(new KeyboardEvent("keyup", { code })));
    };
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("pointerlockchange", onPointerLockChange);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKey);
    };
  }, []);

  return null;
}

/**
 * Degrades pixel density after sustained expensive frames, then restores it after
 * stable headroom. No feature is removed: scene detail stays dynamic.
 */
function AdaptiveQualityController() {
  const setDpr = useThree((state) => state.setDpr);
  const qualityLevel = useRef(0);
  const slowFrames = useRef(0);
  const stableFrames = useRef(0);

  useEffect(() => {
    setDpr(QUALITY_DPR[0]);
  }, [setDpr]);

  useFrame(({ viewport }) => {
    // Every Canvas re-render re-applies its dpr prop; put the current level back.
    if (viewport.dpr !== QUALITY_DPR[qualityLevel.current]) setDpr(QUALITY_DPR[qualityLevel.current]);

    // Judging cost by R3F's delta measured the scheduler, not the renderer: the
    // cap pinned delta near the interval, so nearly every frame counted as stable
    // and the ladder never moved however expensive the scene actually was.
    const budget = 1000 / PROTOTYPE_MAX_FPS;
    const cost = frameCost.ms;

    if (cost > budget * 0.9) {
      slowFrames.current += 1;
      stableFrames.current = 0;
    } else if (cost < budget * 0.6) {
      stableFrames.current += 1;
      slowFrames.current = Math.max(0, slowFrames.current - 1);
    }

    if (slowFrames.current >= 30 && qualityLevel.current < QUALITY_DPR.length - 1) {
      qualityLevel.current += 1;
      setDpr(QUALITY_DPR[qualityLevel.current]);
      slowFrames.current = 0;
      stableFrames.current = 0;
    }
    if (stableFrames.current >= 180 && qualityLevel.current > 0) {
      qualityLevel.current -= 1;
      setDpr(QUALITY_DPR[qualityLevel.current]);
      slowFrames.current = 0;
      stableFrames.current = 0;
    }
  });

  return null;
}

/**
 * Reports a lost WebGL context instead of leaving a silently blank canvas.
 *
 * Six preloaded video textures make a GPU reset a realistic event, and sleep/wake
 * triggers one routinely. Preventing the default lets the browser restore the
 * context, and the demand loop repaints once it returns.
 */
function ContextLossGuard({ onLost }: { onLost: (lost: boolean) => void }) {
  const gl = useThree((state) => state.gl);

  useEffect(() => {
    const canvas = gl.domElement;
    const handleLost = (event: Event) => {
      event.preventDefault();
      onLost(true);
    };
    const handleRestored = () => {
      // The scheduler keeps advancing frames, so the scene repaints on its own.
      onLost(false);
    };
    canvas.addEventListener("webglcontextlost", handleLost);
    canvas.addEventListener("webglcontextrestored", handleRestored);
    return () => {
      canvas.removeEventListener("webglcontextlost", handleLost);
      canvas.removeEventListener("webglcontextrestored", handleRestored);
    };
  }, [gl, onLost]);

  return null;
}

export const PalaceCanvas = memo(function PalaceCanvas({
  rooms,
  onRoom,
  onEvidence,
  focusRoom,
  focusMode = "board",
  activeRoomId = null,
  walkSpeed = "normal",
  onFocusComplete,
  returnToGallery = false,
  onReturnComplete = () => {},
  resetCamera = false,
  onResetComplete = () => {}, 
}: {
  rooms: PalaceRoom[];
  onRoom: (room: PalaceRoom) => void;
  onEvidence: (room: PalaceRoom, source: PalaceRoomSource) => void;
  focusRoom: PalaceRoom | null;
  focusMode?: "board" | "entrance";
  /** The room currently being explored; used for gentle in-world wayfinding. */
  activeRoomId?: number | null;
  walkSpeed?: "slow" | "normal";
  onFocusComplete: () => void;
  returnToGallery?: boolean;
  onReturnComplete?: () => void;
  resetCamera?: boolean;
  onResetComplete?: () => void;
}) {
  const controls = useMemo<KeyboardControlsEntry<Movement>[]>(() => [
    { name: "forward", keys: ["ArrowUp", "KeyW"] },
    { name: "back", keys: ["ArrowDown", "KeyS"] },
    { name: "left", keys: ["ArrowLeft", "KeyA"] },
    { name: "right", keys: ["ArrowRight", "KeyD"] },
    { name: "sprint", keys: ["ShiftLeft", "ShiftRight"] },
  ], []);

  const [contextLost, setContextLost] = useState(false);

  return (
    <KeyboardControls map={controls}>
      {contextLost && (
        <div className="palace-context-lost" role="alert">
          <strong>The 3D view lost its graphics context.</strong>
          <p>This usually follows a display sleep or a graphics driver reset. Reload the page to restore the palace.</p>
        </div>
      )}
      <Canvas
        className="r3f-canvas"
        camera={{
          fov: 58,
          near: 0.1,
          far: 250,
          position: [0, PALACE_EYE_HEIGHT, 18],
          rotation: [0, 0, 0],
          up: [0, 1, 0],
        }}
        dpr={1}
        frameloop="never"
        gl={{ antialias: true, powerPreference: "high-performance" }}
      >
        <color attach="background" args={["#040714"]} />
        {/* The old 50-180 range never engaged: the hall is barely 50 units end to
            end, so nothing in the palace was ever far enough away to fade and the
            far wall rendered at exactly the same contrast as the near one. Pulled
            in to a range the room actually occupies, the depth cue comes back --
            candle haze thickening down the length of the gallery -- while the near
            plane still leaves the whole walking space completely clear. */}
        <fog attach="fog" args={["#0d0a16", 16, 100]} />
        <PrototypeFrameScheduler />
        <NavigationActivityWatcher />
        <AdaptiveQualityController />
        <ContextLossGuard onLost={setContextLost} />
        <Suspense fallback={null}>
          <PalaceWorld
            rooms={rooms}
            onRoom={onRoom}
            onEvidence={onEvidence}
            focusRoom={focusRoom}
            focusMode={focusMode}
            activeRoomId={activeRoomId}
            walkSpeed={walkSpeed}
            onFocusComplete={onFocusComplete}
            returnToGallery={returnToGallery}
            onReturnComplete={onReturnComplete}
            resetCamera={resetCamera}
            onResetComplete={onResetComplete}
          />
        </Suspense>
      </Canvas>
    </KeyboardControls>
  );
});
