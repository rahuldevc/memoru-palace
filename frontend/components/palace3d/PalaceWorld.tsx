"use client";

import {
  Html,
  PointerLockControls,
  Sparkles,
  Text as DreiText,
  useKeyboardControls,
} from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ComponentProps } from "react";
import {
  AdditiveBlending,
  BackSide,
  Camera,
  DoubleSide,
  Euler,
  Group,
  InstancedMesh,
  MathUtils,
  Object3D,
  PerspectiveCamera,
  SRGBColorSpace,
  Texture,
  Vector3,
  VideoTexture,
} from "three";
import type { PalaceRoom, PalaceRoomSource } from "@/lib/api";
import type { Movement } from "./PalaceCanvas";
import { PALACE_EYE_HEIGHT, PALACE_MAX_LOOK_PITCH } from "./camera";
import {
  ContactShadow,
  FlickerLight,
  GlowPool,
  LightShaft,
  PalaceEnvironment,
} from "./atmosphere";
import {
  bannerTexture,
  carpetRunnerTexture,
  cofferedCeilingTexture,
  enchantedCeilingTexture,
  columnCapitalTexture,
  columnShaftTexture,
  galleryWallTexture,
  marbleFloorTextures,
  marbleTrimTexture,
  plinthStoneTexture,
  roomFloorTexture,
  roomWallTexture,
  woodTexture,
} from "./surfaces";
import { markPalaceInteraction } from "./interaction";

/* ========================================================================
   COLLISION SYSTEM — Axis-Aligned Wall Boxes
   ======================================================================== */

interface WallBox {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

const PLAYER_RADIUS = 0.42;
const ROOM_ARTWORK_LOCAL_Z = -4.72;
const ROOM_ARTWORK_CENTER_Y = 3.7;
const ROOM_ARTWORK_VIEW_DISTANCE = 5.95;
// These retain a smooth silhouette while avoiding unnecessary 48-segment geometry
// on every repeated gallery and doorway column.
const COLUMN_SEGMENTS = 32;

/** Warm, restrained accents let visitors tell adjacent semantic rooms apart. */
const ROOM_ACCENTS = ["#c89b72", "#d4af37", "#b97859", "#9b8069", "#b58a56", "#a76c55"];
const BOOK_COLORS = ["#7a4e35", "#a07050", "#6b4a3a", "#b08060", "#8a6650", "#5c3d2a", "#c4956a"];
const BOOK_SPINE_COLORS = ["#8d6047", "#b1805b", "#75594b", "#c0956c", "#96705a", "#6e4a33", "#a67c5a"];

/**
 * drei's Text suspends until its font data is fetched, which never settles when
 * the font CDN is unreachable. Its own boundary means only the label goes
 * missing, not the whole palace.
 */
function Text(props: ComponentProps<typeof DreiText>) {
  return (
    <Suspense fallback={null}>
      <DreiText {...props} />
    </Suspense>
  );
}

function roomAccent(room: PalaceRoom) {
  return ROOM_ACCENTS[Math.abs(room.cluster_id) % ROOM_ACCENTS.length];
}

function circleIntersectsAABB(cx: number, cz: number, r: number, box: WallBox): boolean {
  const closestX = Math.max(box.minX, Math.min(cx, box.maxX));
  const closestZ = Math.max(box.minZ, Math.min(cz, box.maxZ));
  const dx = cx - closestX;
  const dz = cz - closestZ;
  return dx * dx + dz * dz < r * r;
}

function checkCollision(pos: Vector3, boxes: WallBox[]): boolean {
  for (const box of boxes) {
    if (circleIntersectsAABB(pos.x, pos.z, PLAYER_RADIUS, box)) return true;
  }
  return false;
}

function wallSegments(openings: number[], front: number, back: number, halfOpening: number) {
  const sorted = [...new Set(openings)].sort((a, b) => b - a);
  const segments: { start: number; end: number }[] = [];
  let cursor = front;
  sorted.forEach((opening) => {
    const openingFront = Math.min(cursor, opening + halfOpening);
    if (cursor - openingFront > 0.25) segments.push({ start: cursor, end: openingFront });
    cursor = opening - halfOpening;
  });
  if (cursor - back > 0.25) segments.push({ start: cursor, end: back });
  return segments;
}

function buildCollisionBoxes(rooms: PalaceRoom[]): WallBox[] {
  const boxes: WallBox[] = [];
  const front = 24;
  const endRoom = rooms.find((room) => Math.abs(room.position.x) < 1);
  const sideRooms = rooms.filter((room) => Math.abs(room.position.x) >= 1);
  const lowestSideZ = sideRooms.length
    ? Math.min(...sideRooms.map((room) => room.position.z))
    : 1;
  const back = endRoom
    ? endRoom.position.z + 11.2
    : Math.min(-11, lowestSideZ - 7);
  const openings = sideRooms.map((room) => room.position.z);
  const uniqueOpenings = [...new Set(openings)].sort((a, b) => b - a);
  const segments = wallSegments(uniqueOpenings, front, back, 4.3);

  // ── Gallery outer walls ──
  // Left & right walls (solid segments between room openings)
  for (const segment of segments) {
    const z = (segment.start + segment.end) / 2;
    const depth = segment.start - segment.end;
    boxes.push({
      minX: -12.9, maxX: -12.0,
      minZ: z - depth / 2 - 0.15, maxZ: z + depth / 2 + 0.15,
    });
    boxes.push({
      minX: 12.0, maxX: 12.9,
      minZ: z - depth / 2 - 0.15, maxZ: z + depth / 2 + 0.15,
    });
  }

  // Keep a small margin around the gallery's physical column bases so players
  // cannot clip through them when strafing along a room entrance.
  const addPillarCollision = (x: number, z: number, halfExtent: number = 0.52) => {
    boxes.push({
      minX: x - halfExtent,
      maxX: x + halfExtent,
      minZ: z - halfExtent,
      maxZ: z + halfExtent,
    });
  };
  for (const opening of uniqueOpenings) {
    addPillarCollision(-11.92, opening - 4.25);
    addPillarCollision(-11.92, opening + 4.25);
    addPillarCollision(11.92, opening - 4.25);
    addPillarCollision(11.92, opening + 4.25);
  }

  // Front wall.
  // Solid across its whole width, including the portal. It used to be two segments
  // with a gap at |x| < 3.6, which left the entrance open: the doors are modelled
  // shut, but a visitor could walk straight through them and out of the palace into
  // empty space, from where the only thing to see is the back of the hall. Unlike
  // the topic-room archways, which are genuine openings, this one is a closed door.
  //
  // The boundary also stands off further than the wall plane itself, because the
  // entrance bookcases hang on it: their shelf edges and brass tags reach to
  // z = 23.31, and against the old 23.6 line a visitor could get within 0.13 of
  // them -- close enough for the near plane to start slicing the tags open.
  boxes.push({ minX: -12.5, maxX: 12.5, minZ: 23.35, maxZ: 24.4 });

  // Back wall
  if (!endRoom) {
    // Stands off past the archive shelves, which reach 0.9 out from the wall.
    boxes.push({ minX: -12.5, maxX: 12.5, minZ: back - 0.4, maxZ: back + 0.65 });
  } else {
    boxes.push({ minX: -12.5, maxX: -3.6, minZ: back - 0.4, maxZ: back + 0.3 });
    boxes.push({ minX: 3.6, maxX: 12.5, minZ: back - 0.4, maxZ: back + 0.3 });
  }

  // ── Room inner walls (back + sides only — front wall is open entrance) ──
  for (const room of rooms) {
    const rx = room.position.x;
    const rz = room.position.z;
    const ry = room.position.rotation_y ?? 0;
    const c = Math.cos(ry);
    const s = Math.sin(ry);

    const pushWall = (lx1: number, lz1: number, lx2: number, lz2: number, thickness: number = 0.35) => {
      const wx1 = rx + lx1 * c + lz1 * s;
      const wz1 = rz - lx1 * s + lz1 * c;
      const wx2 = rx + lx2 * c + lz2 * s;
      const wz2 = rz - lx2 * s + lz2 * c;
      const minX = Math.min(wx1, wx2) - thickness / 2;
      const maxX = Math.max(wx1, wx2) + thickness / 2;
      const minZ = Math.min(wz1, wz2) - thickness / 2;
      const maxZ = Math.max(wz1, wz2) + thickness / 2;
      boxes.push({ minX, maxX, minZ, maxZ });
    };
    const pushFurniture = (localX: number, localZ: number, width: number, depth: number) => {
      const corners = [
        [localX - width / 2, localZ - depth / 2],
        [localX - width / 2, localZ + depth / 2],
        [localX + width / 2, localZ - depth / 2],
        [localX + width / 2, localZ + depth / 2],
      ].map(([lx, lz]) => ({
        x: rx + lx * c + lz * s,
        z: rz - lx * s + lz * c,
      }));
      boxes.push({
        minX: Math.min(...corners.map((corner) => corner.x)) - 0.08,
        maxX: Math.max(...corners.map((corner) => corner.x)) + 0.08,
        minZ: Math.min(...corners.map((corner) => corner.z)) - 0.08,
        maxZ: Math.max(...corners.map((corner) => corner.z)) + 0.08,
      });
    };

    // Back wall (solid — opposite entrance)
    pushWall(-6, -5, 6, -5);
    // Left wall (solid)
    pushWall(-6, -5, -6, 5);
    // Right wall (solid)
    pushWall(6, -5, 6, 5);
    // Bookshelves and source stands receive a compact collision margin. The
    // centre stays completely open for the memory cue and board interaction.
    pushFurniture(-5.55, 0.2, 0.9, 7.6);
    pushFurniture(5.55, 0.2, 0.9, 7.6);
    // One per drawn plinth, in the same slots SourcePlinth uses.
    room.sources.slice(0, 4).forEach((_, index) => {
      pushFurniture(index % 2 === 0 ? -4.3 : 4.3, -1.4 + Math.floor(index / 2) * 2.5, 1.3, 1.3);
    });
    // NOTE: front wall segments are intentionally omitted.
    // The gallery wall opening is the only collision boundary at the entrance.
    // This lets players walk through the archway while side/back walls still
    // block room-to-room clipping.
  }

  return boxes;
}

/* ========================================================================
   PALACE WORLD
   ======================================================================== */

/**
 * Rooms pair across the gallery. An odd count gets one empty mirror room, so the
 * last doorway never faces a bare opening: no sources, image, crest, or interaction.
 */
function withEmptyPair(rooms: PalaceRoom[]): PalaceRoom[] {
  if (rooms.length % 2 === 0) return rooms;
  const last = rooms[rooms.length - 1];
  const empty: PalaceRoom = {
    ...last,
    id: -1,
    cluster_id: Math.max(...rooms.map((room) => room.cluster_id)) + 1,
    name: "",
    summary: "",
    keywords: [],
    image_url: "",
    video_url: null,
    chunk_count: 0,
    sources: [],
    page_index: [],
    position: { ...last.position, x: -last.position.x, rotation_y: -last.position.rotation_y },
  };
  return [...rooms, empty];
}

export function PalaceWorld({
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
  activeRoomId?: number | null;
  walkSpeed?: "slow" | "normal";
  onFocusComplete: () => void;
  returnToGallery?: boolean;
  onReturnComplete?: () => void;
  resetCamera?: boolean;
  onResetComplete?: () => void;
}) {
  const pointerLockRef = useRef<any>(null);
  const galleryRooms = useMemo(() => withEmptyPair(rooms), [rooms]);

  useEffect(() => {
    if (focusRoom || returnToGallery || resetCamera) {
      try {
        document.exitPointerLock?.();
        pointerLockRef.current?.unlock?.();
      } catch {}
    }
  }, [focusRoom, returnToGallery, resetCamera]);

  return (
    <>
      {/* Gives every metallic surface something to reflect. Without it the palace's
          gilding -- all of it at metalness 0.78 or above -- shaded to near-black. */}
      <PalaceEnvironment />

      {/* Prototype lighting is intentionally shadow-free: material contrast,
          emissive lamps, and ambient light keep the scene readable at low cost.

          The flat terms are deliberately restrained. Carrying hemisphere at 1.15
          plus ambient at 0.55 on top of a dozen candle lamps left the marble
          near-white and evenly bright from the door to the far wall, which read as
          a daylit museum rather than a candlelit hall: with nothing falling off
          with distance the eye had no depth cue at all. Pulled back, the lamps and
          the reflection probe carry the room and the depth returns. */}
      <hemisphereLight args={["#dfe8ff", "#6d5744", 0.42]} />
      <ambientLight color="#fff2e2" intensity={0.3} />
      <directionalLight intensity={0.95} color="#ffe6c4" position={[18, 28, 14]} />
      {/* Cool counter-light from the opposite side, so column shafts and door jambs
          keep a lit edge on both faces instead of turning into flat silhouettes. */}
      <directionalLight intensity={0.34} color="#9fb6e8" position={[-16, 22, -18]} />
      <GrandHall rooms={galleryRooms} activeRoomId={activeRoomId ?? focusRoom?.id ?? null} />
      <Sparkles
        count={120}
        scale={[40, 10, 40]}
        size={1.6}
        speed={0.12}
        opacity={0.18}
        color="#d4a574"
      />
      {/* A second, lower and slower drift of motes. The high layer alone sat above
          eye level where it never crossed anything; this one hangs in the walking
          space, so the air itself reads as occupied. */}
      <Sparkles
        position={[0, 2.1, 0]}
        count={70}
        scale={[26, 3.4, 46]}
        size={1.1}
        speed={0.045}
        opacity={0.13}
        color="#ffd9a6"
      />
      {galleryRooms.map((room) => (
        <TopicRoom
          key={room.id}
          room={room}
          empty={room.id < 0}
          onSelect={onRoom}
          onEvidence={onEvidence}
          active={room.id === activeRoomId || room.id === focusRoom?.id}
        />
      ))}
      <Player
        rooms={galleryRooms}
        focusRoom={focusRoom}
        focusMode={focusMode}
        walkSpeed={walkSpeed}
        onFocusComplete={onFocusComplete}
        returnToGallery={returnToGallery}
        onReturnComplete={onReturnComplete}
        resetCamera={resetCamera}
        onResetComplete={onResetComplete}
      />
      <PointerLockControls
        ref={pointerLockRef}
        selector="#enter-walkthrough"
        enabled={!focusRoom && !returnToGallery && !resetCamera}
        minPolarAngle={Math.PI / 2 - PALACE_MAX_LOOK_PITCH}
        maxPolarAngle={Math.PI / 2 + PALACE_MAX_LOOK_PITCH}
      />
      {/* Must stay after PointerLockControls: its effect has to run second. */}
      <PointerLockSync controlsRef={pointerLockRef} enabled={!focusRoom && !returnToGallery && !resetCamera} />
    </>
  );
}

/**
 * Patches two behaviours of drei's PointerLockControls.
 *
 * It aims every ray at the screen centre even while the cursor is free, so hover
 * and click ignored the mouse. And it misses a lock taken while it was disabled
 * (a scripted camera move), which left mouse-look dead.
 */
function PointerLockSync({ controlsRef, enabled }: { controlsRef: { current: any }; enabled: boolean }) {
  const setEvents = useThree((state) => state.setEvents);

  useEffect(() => {
    setEvents({
      compute(event, state) {
        const locked = Boolean(document.pointerLockElement);
        const x = locked ? state.size.width / 2 : event.offsetX;
        const y = locked ? state.size.height / 2 : event.offsetY;
        state.pointer.set((x / state.size.width) * 2 - 1, -(y / state.size.height) * 2 + 1);
        state.raycaster.setFromCamera(state.pointer, state.camera);
      },
    });
    const lock = controlsRef.current;
    if (enabled && lock) lock.isLocked = document.pointerLockElement === lock.domElement;
  }, [controlsRef, enabled, setEvents]);

  return null;
}

/* ========================================================================
   PLAYER — with wall collision & horizon lock
   ======================================================================== */

/** What the keyboard reads as while the visitor is typing or a dialog is open. */
const NO_KEYS: Record<Movement, boolean> = { forward: false, back: false, left: false, right: false, sprint: false };

function isTyping() {
  if (document.pointerLockElement) return false;
  const focused = document.activeElement;
  return focused instanceof HTMLInputElement
    || focused instanceof HTMLTextAreaElement
    || focused instanceof HTMLSelectElement
    || document.body.classList.contains("modal-open");
}

function Player({
  rooms,
  focusRoom,
  focusMode = "board",
  walkSpeed = "normal",
  onFocusComplete,
  returnToGallery = false,
  onReturnComplete = () => {},
  resetCamera = false,
  onResetComplete = () => {},
}: {
  rooms: PalaceRoom[];
  focusRoom: PalaceRoom | null;
  focusMode?: "board" | "entrance";
  walkSpeed?: "slow" | "normal";
  onFocusComplete: () => void;
  returnToGallery?: boolean;
  onReturnComplete?: () => void;
  resetCamera?: boolean;
  onResetComplete?: () => void;
}) {
  const [, getKeys] = useKeyboardControls<Movement>();
  const forward = useRef(new Vector3());
  const side = useRef(new Vector3());
  const proposedPosition = useRef(new Vector3());
  const proposedXPosition = useRef(new Vector3());
  const proposedZPosition = useRef(new Vector3());
  const desiredMove = useRef(new Vector3());
  const smoothedMove = useRef(new Vector3());
  const returnTarget = useRef(new Vector3());
  const resetTarget = useRef(new Vector3(0, PALACE_EYE_HEIGHT, 18));
  const focusTarget = useRef<Vector3 | null>(null);
  const focusYaw = useRef(0);
  const focusPitch = useRef(0);
  const uprightRotation = useRef(new Euler(0, 0, 0, "YXZ"));
  const bobPhase = useRef(0);
  const complete = useRef(onFocusComplete);
  const returnComplete = useRef(onReturnComplete);
  const resetComplete = useRef(onResetComplete);

  const wallBoxes = useMemo(() => buildCollisionBoxes(rooms), [rooms]);
  // Deep palaces run past -38, so the safety bound follows the last room.
  const minZ = useMemo(() => Math.min(-38, ...rooms.map((room) => room.position.z - 12)), [rooms]);

  useEffect(() => {
    complete.current = onFocusComplete;
  }, [onFocusComplete]);

  useEffect(() => {
    returnComplete.current = onReturnComplete;
  }, [onReturnComplete]);

  useEffect(() => {
    resetComplete.current = onResetComplete;
  }, [onResetComplete]);

  useEffect(() => {
    if (!focusRoom) {
      focusTarget.current = null;
      return;
    }
    const rotation = focusRoom.position.rotation_y ?? 0;
    const entranceDirection = new Vector3(Math.sin(rotation), 0, Math.cos(rotation));
    // Board mode frames the complete mnemonic; entrance mode steps back to the
    // threshold so a visitor can re-orient before walking out.
    const localViewZ = focusMode === "entrance"
      ? 3.65
      : ROOM_ARTWORK_LOCAL_Z + ROOM_ARTWORK_VIEW_DISTANCE;
    const boardDistance = focusMode === "entrance"
      ? localViewZ - ROOM_ARTWORK_LOCAL_Z
      : ROOM_ARTWORK_VIEW_DISTANCE;
    focusTarget.current = new Vector3(
      focusRoom.position.x + entranceDirection.x * localViewZ,
      PALACE_EYE_HEIGHT,
      focusRoom.position.z + entranceDirection.z * localViewZ,
    );
    focusYaw.current = rotation;
    focusPitch.current = Math.atan2(
      ROOM_ARTWORK_CENTER_Y - PALACE_EYE_HEIGHT,
      boardDistance,
    );
  }, [focusMode, focusRoom]);

  useFrame(({ camera }, delta) => {
    // Scripted camera moves are animations too: without this they would play back
    // at the idle cap and arrive at the room in visible steps.
    if (resetCamera || returnToGallery || focusTarget.current) markPalaceInteraction(250);

    const rotation = uprightRotation.current.setFromQuaternion(camera.quaternion, "YXZ");
    rotation.x = MathUtils.clamp(rotation.x, -PALACE_MAX_LOOK_PITCH, PALACE_MAX_LOOK_PITCH);
    rotation.z = 0;
    camera.rotation.order = "YXZ";
    camera.up.set(0, 1, 0);

    if (resetCamera) {
      smoothedMove.current.set(0, 0, 0);
      const target = resetTarget.current;
      const factor = 1 - Math.exp(-delta * 3.6);
      camera.position.lerp(target, factor);
      const nextYaw = rotation.y + shortestAngle(-rotation.y) * factor;
      const nextPitch = MathUtils.lerp(rotation.x, 0, factor);
      rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.quaternion.setFromEuler(rotation);
      camera.rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.up.set(0, 1, 0);
      if (camera.position.distanceTo(target) < 0.12 && Math.abs(nextYaw) < 0.03 && Math.abs(nextPitch) < 0.03) {
        camera.position.copy(target);
        rotation.set(0, 0, 0, "YXZ");
        camera.quaternion.setFromEuler(rotation);
        camera.rotation.set(0, 0, 0, "YXZ");
        resetComplete.current();
      }
      return;
    }

    if (returnToGallery) {
      const target = returnTarget.current.set(0, PALACE_EYE_HEIGHT, camera.position.z);
      const factor = 1 - Math.exp(-delta * 3.4);
      camera.position.lerp(target, factor);
      const yawDelta = shortestAngle(0 - rotation.y);
      const nextYaw = rotation.y + yawDelta * factor;
      const nextPitch = MathUtils.lerp(rotation.x, 0, factor);
      rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.quaternion.setFromEuler(rotation);
      camera.rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.up.set(0, 1, 0);
      camera.position.y = PALACE_EYE_HEIGHT;

      if (
        camera.position.distanceTo(target) < 0.15
        && Math.abs(shortestAngle(0 - rotation.y)) < 0.04
        && Math.abs(nextPitch) < 0.03
      ) {
        camera.position.copy(target);
        rotation.set(0, 0, 0, "YXZ");
        camera.quaternion.setFromEuler(rotation);
        camera.rotation.set(0, 0, 0, "YXZ");
        camera.up.set(0, 1, 0);
        returnComplete.current();
      }
      return;
    }

    if (focusTarget.current) {
      const factor = 1 - Math.exp(-delta * 3.1);
      camera.position.lerp(focusTarget.current, factor);
      const yawDelta = shortestAngle(focusYaw.current - rotation.y);
      const nextYaw = rotation.y + yawDelta * factor;
      const nextPitch = MathUtils.lerp(rotation.x, focusPitch.current, factor);
      rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.quaternion.setFromEuler(rotation);
      camera.rotation.set(nextPitch, nextYaw, 0, "YXZ");
      camera.up.set(0, 1, 0);
      camera.position.y = PALACE_EYE_HEIGHT;

      const remainingYaw = shortestAngle(focusYaw.current - rotation.y);
      if (
        camera.position.distanceTo(focusTarget.current) < 0.12
        && Math.abs(remainingYaw) < 0.03
        && Math.abs(rotation.x - focusPitch.current) < 0.03
      ) {
        camera.position.copy(focusTarget.current);
        rotation.set(focusPitch.current, focusYaw.current, 0, "YXZ");
        camera.quaternion.setFromEuler(rotation);
        camera.rotation.set(focusPitch.current, focusYaw.current, 0, "YXZ");
        camera.up.set(0, 1, 0);
        focusTarget.current = null;
        complete.current();
      }
      return;
    }

    camera.quaternion.setFromEuler(rotation);
    camera.rotation.set(rotation.x, rotation.y, 0, "YXZ");
    camera.up.set(0, 1, 0);

    const keys = isTyping() ? NO_KEYS : getKeys();
    const speed = (walkSpeed === "slow" ? 2.8 : keys.sprint ? 9.2 : 5.4) * Math.min(delta, 0.05);
    camera.getWorldDirection(forward.current);
    forward.current.y = 0;
    forward.current.normalize();
    side.current.crossVectors(forward.current, camera.up).normalize();

    // Gentle acceleration/deceleration keeps first-person movement comfortable
    // while retaining the collision system's original axis-sliding behavior.
    const desired = desiredMove.current.set(0, 0, 0);
    if (keys.forward) desired.add(forward.current);
    if (keys.back) desired.sub(forward.current);
    if (keys.left) desired.sub(side.current);
    if (keys.right) desired.add(side.current);
    if (desired.lengthSq() > 0) desired.normalize().multiplyScalar(speed);
    const smoothing = 1 - Math.exp(-delta * 13);
    smoothedMove.current.lerp(desired, smoothing);

    // Hold the full frame rate while the visitor is still gliding, including the
    // short deceleration after a key is released, so walking never ends in a jerk.
    if (smoothedMove.current.lengthSq() > 1e-8) markPalaceInteraction(250);

    // ── Collision-aware movement ──
    // Reuse vectors here: this path runs every frame while walking, so avoiding
    // clone/new allocations prevents garbage-collection stutters on low-end CPUs.
    const proposed = proposedPosition.current.copy(camera.position).add(smoothedMove.current);
    proposed.y = PALACE_EYE_HEIGHT;

    if (!checkCollision(proposed, wallBoxes)) {
      camera.position.copy(proposed);
    } else {
      // Try sliding along individual axes without allocating more vectors.
      const proposedX = proposedXPosition.current.copy(camera.position);
      proposedX.x = proposed.x;
      proposedX.y = PALACE_EYE_HEIGHT;
      if (!checkCollision(proposedX, wallBoxes)) {
        camera.position.x = proposed.x;
      }
      const proposedZ = proposedZPosition.current.copy(camera.position);
      proposedZ.z = proposed.z;
      proposedZ.y = PALACE_EYE_HEIGHT;
      if (!checkCollision(proposedZ, wallBoxes)) {
        camera.position.z = proposed.z;
      }
    }

    // Hard safety bounds
    camera.position.x = Math.max(-38, Math.min(38, camera.position.x));
    camera.position.z = Math.max(minZ, Math.min(38, camera.position.z));

    // ── Head bob ──
    // A first-person camera that glides at a perfectly fixed height reads as a
    // drone, not a person, and it is the single cheapest thing that was missing
    // from the walkthrough. The phase advances with distance covered rather than
    // with time, so the step rate follows the walk and doubles under sprint by
    // itself, and it stops dead when the visitor does rather than bobbing on the
    // spot. Amplitude is tied to current speed so the settle at the end of a walk
    // eases out instead of cutting off.
    const travelled = smoothedMove.current.length();
    bobPhase.current += travelled * 2.9;
    const bobStrength = Math.min(1, travelled / 0.16);
    const bob = Math.sin(bobPhase.current) * 0.032 * bobStrength;
    camera.position.y = PALACE_EYE_HEIGHT + bob;

    // A small field-of-view widening under sprint. It is the standard cue for
    // speed and it costs one projection-matrix rebuild on the frames where the
    // value actually moves.
    if (isPerspective(camera)) {
      const targetFov = keys.sprint && travelled > 0.02 ? 62.5 : 58;
      const nextFov = MathUtils.lerp(camera.fov, targetFov, 1 - Math.exp(-delta * 6));
      if (Math.abs(nextFov - camera.fov) > 0.01) {
        camera.fov = nextFov;
        camera.updateProjectionMatrix();
      }
    }
  });
  return null;
}

/** Narrows the R3F camera union to the perspective camera the palace actually uses. */
function isPerspective(camera: Camera): camera is PerspectiveCamera {
  return (camera as PerspectiveCamera).isPerspectiveCamera === true;
}

function shortestAngle(angle: number) {
  return Math.atan2(Math.sin(angle), Math.cos(angle));
}

/* ========================================================================
   GRAND HALL
   ======================================================================== */

function GrandHall({
  rooms,
  activeRoomId,
}: {
  rooms: PalaceRoom[];
  activeRoomId: number | null;
}) {
  const front = 24;
  const endRoom = rooms.find((room) => Math.abs(room.position.x) < 1);
  const sideRooms = rooms.filter((room) => Math.abs(room.position.x) >= 1);
  const lowestSideZ = sideRooms.length
    ? Math.min(...sideRooms.map((room) => room.position.z))
    : 1;
  const back = endRoom
    ? endRoom.position.z + 11.2
    : Math.min(-11, lowestSideZ - 7);
  const depth = front - back;
  const centerZ = (front + back) / 2;
  const openings = sideRooms.map((room) => room.position.z);
  const uniqueOpenings = [...new Set(openings)].sort((a, b) => b - a);
  const segments = wallSegments(uniqueOpenings, front, back, 4.3);
  // Midpoint between consecutive arch openings: the centre of each solid pier.
  const sconceZ = uniqueOpenings
    .slice(0, -1)
    .map((z, index) => (z + uniqueOpenings[index + 1]) / 2);
  // Moonlight shafts are spaced along the hall rather than tied to the bays, so a
  // palace with two rooms and one with eight both get an even, unhurried rhythm.
  const shaftCount = Math.max(3, Math.min(6, Math.round(depth / 9)));
  const shaftZ = Array.from(
    { length: shaftCount },
    (_, index) => back + ((index + 0.5) * depth) / shaftCount,
  );

  return (
    <group>
      {/* A custom marble, mosaic, and woven-carpet floor keeps the gallery distinct from the rooms. */}
      <GrandHallFloor
        front={front}
        back={back}
        centerZ={centerZ}
        depth={depth}
        sideRooms={sideRooms}
      />

      {/* === HOGWARTS GREAT HALL ENCHANTED CEILING & FLOATING CANDLES === */}
      <HogwartsEnchantedCeiling centerZ={centerZ} depth={depth} />
      <FloatingCandlesField front={front} back={back} depth={depth} />

      {/* === WALLS === */}
      {segments.flatMap((segment, index) => {
        const segmentDepth = segment.start - segment.end;
        const z = (segment.start + segment.end) / 2;
        return [
          <GalleryWall key={`left-${index}`} x={-12.55} z={z} depth={segmentDepth} />,
          <GalleryWall key={`right-${index}`} x={12.55} z={z} depth={segmentDepth} />,
        ];
      })}

      <FrontWall z={front} />
      <BackWall z={back} hasEndRoom={Boolean(endRoom)} />

      {/* === CORINTHIAN COLUMNS ===
          Each one gets a painted contact patch. The palace renders without shadow
          maps, so before this every column met the marble on a hard seam and read
          as pasted onto the floor rather than standing on it. */}
      {uniqueOpenings.flatMap((z, index) => [
        <Column key={`lc-a-${index}`} position={[-11.80, 0, z - 4.25]} radius={0.34} height={7.1} />,
        <Column key={`lc-b-${index}`} position={[-11.80, 0, z + 4.25]} radius={0.34} height={7.1} />,
        <Column key={`rc-a-${index}`} position={[11.80, 0, z - 4.25]} radius={0.34} height={7.1} />,
        <Column key={`rc-b-${index}`} position={[11.80, 0, z + 4.25]} radius={0.34} height={7.1} />,
        <ContactShadow key={`lcs-a-${index}`} position={[-11.80, 0.112, z - 4.25]} radius={1.15} opacity={0.42} />,
        <ContactShadow key={`lcs-b-${index}`} position={[-11.80, 0.112, z + 4.25]} radius={1.15} opacity={0.42} />,
        <ContactShadow key={`rcs-a-${index}`} position={[11.80, 0.112, z - 4.25]} radius={1.15} opacity={0.42} />,
        <ContactShadow key={`rcs-b-${index}`} position={[11.80, 0.112, z + 4.25]} radius={1.15} opacity={0.42} />,
      ])}

      {/* === WALL SCONCES ===
          Centred on the pier between each pair of arches. Offsetting a fixed 5.2
          from every opening put them at a different place within each bay, which
          is what made the spacing look arbitrary. */}
      {sconceZ.flatMap((z, index) => [
        <WallSconce key={`sconce-l-${index}`} position={[-12.2, 4.4, z]} rotationY={Math.PI / 2} seed={index * 1.7} />,
        <WallSconce key={`sconce-r-${index}`} position={[12.2, 4.4, z]} rotationY={-Math.PI / 2} seed={index * 1.7 + 0.9} />,
        // The pool each sconce throws down the wall onto the marble. Without it the
        // lamps lit the air and nothing else, which is the giveaway that a light
        // has no falloff surface to land on.
        <GlowPool key={`sconce-pool-l-${index}`} position={[-11.1, 0.118, z]} radius={2.6} opacity={0.17} />,
        <GlowPool key={`sconce-pool-r-${index}`} position={[11.1, 0.118, z]} radius={2.6} opacity={0.17} />,
        // Hung on the same pier as the sconce, in the upper wall the sconce cannot
        // reach. That stretch -- roughly five metres of plain plaster above every
        // lamp -- was the largest empty surface in the palace.
        <WallBanner key={`banner-l-${index}`} side={-1} z={z} variant={index} />,
        <WallBanner key={`banner-r-${index}`} side={1} z={z} variant={index + 1} />,
      ])}

      {/* === MOONLIGHT THROUGH THE ENCHANTED CEILING ===
          Wide, very faint columns of haze falling the full height of the hall. They
          are what makes the vault overhead feel open to a sky rather than painted:
          the ceiling is a lit texture, and until something visibly came down out of
          it the two never connected. */}
      {shaftZ.map((z, index) => (
        <LightShaft
          key={`moonshaft-${index}`}
          position={[index % 2 ? 4.1 : -4.1, 9.3, z]}
          width={7.4}
          height={9.2}
          color="#b6ccff"
          opacity={0.1}
        />
      ))}

      {/* Benches and urns removed: they cluttered the corridor without adding
          anything the visitor uses. */}

      <GrandStair position={[0, 0, front - 1.8]} />
      <ContactShadow position={[0, 0.115, front - 1.1]} radius={4.6} stretch={0.62} opacity={0.32} />
    </group>
  );
}

function GrandHallFloor({
  front,
  back,
  centerZ,
  depth,
  sideRooms,
}: {
  front: number;
  back: number;
  centerZ: number;
  depth: number;
  sideRooms: PalaceRoom[];
}) {
  const columnCount = 8;
  const rowCount = Math.min(28, Math.max(10, Math.ceil(depth / 2.8)));
  const tileWidth = 22.8 / columnCount;
  const tileDepth = depth / rowCount;
  const marblePalette = ["#f3e7d8", "#dfc5aa", "#ead6bf", "#d3ac8b"];

  return (
    <group>
      {/* Deep travertine foundation and a raised, hand-set marble field. */}
      <mesh position={[0, -0.12, centerZ]}>
        <boxGeometry args={[26, 0.3, depth + 1]} />
        <meshStandardMaterial color="#b99577" roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[0, -0.025, centerZ]}>
        <boxGeometry args={[24.8, 0.12, depth + 0.28]} />
        <meshStandardMaterial color="#e8d5c1" roughness={0.4} metalness={0.14} />
      </mesh>

      {/* Polished marble slabs painted into one repeating texture. This carries
          veining, grout shadow and a roughness map that a field of flat boxes
          cannot, and draws the whole floor once instead of per tile. */}
      <MarbleFloorSurface
        centerZ={centerZ}
        depth={depth}
        columnCount={columnCount}
        rowCount={rowCount}
      />

      {/* Framing marble rails and fine gilded perimeter lines. */}
      {[-11.68, 11.68].map((x) => (
        <group key={`floor-rail-${x}`}>
          <mesh position={[x, 0.07, centerZ]}>
            <boxGeometry args={[0.62, 0.035, depth - 0.25]} />
            <meshStandardMaterial color="#9d7659" roughness={0.42} metalness={0.23} />
          </mesh>
          <mesh position={[x > 0 ? x - 0.22 : x + 0.22, 0.092, centerZ]}>
            <boxGeometry args={[0.045, 0.018, depth - 0.55]} />
            <meshStandardMaterial color="#d4af37" roughness={0.18} metalness={0.78} />
          </mesh>
        </group>
      ))}
      {[front - 0.35, back + 0.35].map((z) => (
        <mesh key={`floor-end-cap-${z}`} position={[0, 0.075, z]}>
          <boxGeometry args={[23.7, 0.03, 0.42]} />
          <meshStandardMaterial color="#a47a5d" roughness={0.4} metalness={0.22} />
        </mesh>
      ))}

      {/* A woven Aubusson runner grounds the long axis of the hall. The weave,
          guard borders and medallions are painted into one repeating texture, so
          the whole carpet is a single quad rather than a stack of thin boxes. */}
      <HallRunner centerZ={centerZ} depth={depth} />

      {/* No threshold rugs. Laid across the marble they read as flat panels rather
          than textiles, and the wayfinding inlays already mark each wing. */}
    </group>
  );
}

function HallRunner({ centerZ, depth }: { centerZ: number; depth: number }) {
  // One texture tile is roughly a 6-unit length of carpet, so the medallions repeat
  // at a believable spacing however long the hall turns out to be.
  const map = useMemo(() => carpetRunnerTexture(Math.max(2, Math.round(depth / 6))), [depth]);

  return (
    <group>
      {/* A shallow pile slab gives the runner a real edge where it meets the marble. */}
      <mesh position={[0, 0.075, centerZ]}>
        <boxGeometry args={[5.9, 0.055, depth - 1.0]} />
        <meshStandardMaterial color="#3c1a16" roughness={0.98} />
      </mesh>
      <mesh position={[0, 0.104, centerZ]} rotation-x={-Math.PI / 2}>
        <planeGeometry args={[5.78, depth - 1.06]} />
        <meshStandardMaterial map={map} roughness={0.97} metalness={0} />
      </mesh>
    </group>
  );
}

function HogwartsEnchantedCeiling({ centerZ, depth }: { centerZ: number; depth: number }) {
  const skyMap = useMemo(
    () => enchantedCeilingTexture(2, Math.max(2, Math.round(depth / 3.5))),
    [depth],
  );

  return (
    <group>
      {/* Outer midnight obsidian vault cap */}
      <mesh position={[0, 9.6, centerZ]}>
        <boxGeometry args={[26, 0.35, depth + 1]} />
        <meshStandardMaterial color="#040612" roughness={0.95} />
      </mesh>

      {/* Enchanted Starry Night Sky Plane with glowing nebulae, stars, and constellations */}
      <mesh position={[0, 9.48, centerZ]} rotation-x={Math.PI / 2}>
        <planeGeometry args={[24.4, depth]} />
        <meshStandardMaterial
          map={skyMap}
          roughness={0.7}
          metalness={0.08}
          emissive="#0a1228"
          emissiveIntensity={0.65}
        />
      </mesh>

      {/* 3D Twinkling Stardust & Magical Starlight below the celestial sky */}
      <Sparkles
        position={[0, 9.15, centerZ]}
        scale={[22, 1.2, depth - 1.5]}
        count={85}
        size={3.6}
        speed={0.35}
        color="#e3f0ff"
        opacity={0.88}
      />

      {/* Side wall upper friezes to seamlessly enclose the upper gallery walls */}
      <mesh position={[-12.65, 8.2, centerZ]}>
        <boxGeometry args={[0.45, 2.8, depth + 0.5]} />
        <meshStandardMaterial color="#22160e" roughness={0.88} />
      </mesh>
      <mesh position={[12.65, 8.2, centerZ]}>
        <boxGeometry args={[0.45, 2.8, depth + 0.5]} />
        <meshStandardMaterial color="#22160e" roughness={0.88} />
      </mesh>
    </group>
  );
}

interface FloatingCandle {
  x: number;
  baseY: number;
  z: number;
  scale: number;
  phase: number;
  speed: number;
}

function FloatingCandlesField({
  front,
  back,
  depth,
}: {
  front: number;
  back: number;
  depth: number;
}) {
  const candles = useMemo(() => {
    const list: FloatingCandle[] = [];
    const count = 145;
    let s = 1991;
    const rng = () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };

    for (let i = 0; i < count; i++) {
      const x = (rng() - 0.5) * 15.5; // Spread across hall width
      const baseY = 6.4 + rng() * 2.25; // Floating elevations (6.4 to 8.65)
      const z = back + 2.5 + rng() * (depth - 5.0); // Spread across hall length
      const scale = 0.78 + rng() * 0.44;
      const phase = rng() * Math.PI * 2;
      const speed = 0.7 + rng() * 0.8;
      list.push({ x, baseY, z, scale, phase, speed });
    }
    return list;
  }, [back, depth]);

  const candleMeshRef = useRef<InstancedMesh>(null);
  const flameMeshRef = useRef<InstancedMesh>(null);
  const haloMeshRef = useRef<InstancedMesh>(null);

  const dummy = useMemo(() => new Object3D(), []);

  // Update candle matrix with gentle floating bobbing animation
  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    const candleMesh = candleMeshRef.current;
    const flameMesh = flameMeshRef.current;
    const haloMesh = haloMeshRef.current;
    if (!candleMesh || !flameMesh || !haloMesh) return;

    candles.forEach((c, i) => {
      const y = c.baseY + Math.sin(t * c.speed + c.phase) * 0.12;
      // Each flame breathes on its own phase and at its own rate. A field of 145
      // identically-sized spheres bobbing in lockstep read as ornaments; the
      // uneven pulse is what makes them read as burning.
      const flicker = 1 + Math.sin(t * 7.4 + c.phase * 3.1) * 0.13
        + Math.sin(t * 3.1 + c.phase) * 0.07;

      // Candle wax body
      dummy.position.set(c.x, y, c.z);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.setScalar(c.scale);
      dummy.updateMatrix();
      candleMesh.setMatrixAt(i, dummy.matrix);

      // Flame — stretched slightly on the vertical, the way a flame actually sits.
      dummy.position.set(c.x, y + 0.25 * c.scale, c.z);
      dummy.scale.set(c.scale * flicker, c.scale * (1.35 + (flicker - 1) * 1.6), c.scale * flicker);
      dummy.updateMatrix();
      flameMesh.setMatrixAt(i, dummy.matrix);

      // Halo glow — swells with the flame so the bloom tracks its source.
      dummy.position.set(c.x, y + 0.25 * c.scale, c.z);
      dummy.scale.setScalar(c.scale * flicker);
      dummy.updateMatrix();
      haloMesh.setMatrixAt(i, dummy.matrix);
    });

    candleMesh.instanceMatrix.needsUpdate = true;
    flameMesh.instanceMatrix.needsUpdate = true;
    haloMesh.instanceMatrix.needsUpdate = true;
  });

  // Lighting zones for the floating candles along the hall
  const lightZ = useMemo(() => {
    const count = Math.max(3, Math.floor(depth / 7));
    return Array.from({ length: count }, (_, i) => front - 5 - (i * (depth - 9)) / (count - 1));
  }, [front, depth]);

  return (
    <group>
      {/* 1. Wax Candle Cylinders */}
      <instancedMesh ref={candleMeshRef} args={[undefined, undefined, candles.length]}>
        <cylinderGeometry args={[0.044, 0.052, 0.44, 8]} />
        <meshStandardMaterial color="#fff6e8" roughness={0.42} />
      </instancedMesh>

      {/* 2. Golden Emissive Candle Flames. Held out of tone mapping so they clip to
             white at the core instead of being rolled off to cream. */}
      <instancedMesh ref={flameMeshRef} args={[undefined, undefined, candles.length]}>
        <sphereGeometry args={[0.068, 8, 6]} />
        <meshBasicMaterial color="#fff0c0" toneMapped={false} />
      </instancedMesh>

      {/* 3. Soft Glowing Flame Halos. Additive rather than a plain transparent
             sphere: blended normally these washed grey against the dark vault,
             where added light stays warm however dark the background behind it. */}
      <instancedMesh ref={haloMeshRef} args={[undefined, undefined, candles.length]}>
        <sphereGeometry args={[0.16, 8, 6]} />
        <meshBasicMaterial
          color="#ff9c2e"
          transparent
          opacity={0.3}
          blending={AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </instancedMesh>

      {/* Warm ambient candle lighting distributed through the floating candle field.
          These flicker as one body of fire rather than in step, which is what stops
          the whole hall's light from visibly pulsing on a single beat. */}
      {lightZ.map((z, idx) => (
        <FlickerLight
          key={`candle-light-${idx}`}
          position={[0, 7.5, z]}
          color="#ffdf9c"
          intensity={3.6}
          distance={22}
          seed={idx * 2.3}
          amount={0.1}
        />
      ))}
    </group>
  );
}

function MarbleFloorSurface({
  centerZ,
  depth,
  columnCount,
  rowCount,
}: {
  centerZ: number;
  depth: number;
  columnCount: number;
  rowCount: number;
}) {
  // The texture canvas holds a 2x2 slab block, so half as many repeats as slabs
  // keeps every painted grout line landing on a real slab seam.
  const { map, roughnessMap } = useMemo(
    () => marbleFloorTextures(Math.max(1, columnCount / 2), Math.max(1, rowCount / 2)),
    [columnCount, rowCount],
  );

  return (
    <mesh position={[0, 0.048, centerZ]} rotation-x={-Math.PI / 2}>
      <planeGeometry args={[22.8, depth]} />
      <meshStandardMaterial
        map={map}
        roughnessMap={roughnessMap}
        roughness={1}
        metalness={0.12}
      />
    </mesh>
  );
}

function GalleryWall({ x, z, depth }: { x: number; z: number; depth: number }) {
  const side = x < 0 ? -1 : 1;
  const wallMap = useMemo(() => galleryWallTexture(Math.max(1, Math.round(depth / 4)), 1), [depth]);

  return (
    <group>
      <mesh position={[x, 4.75, z]}>
        <boxGeometry args={[0.38, 9.5, depth]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[x + side * 0.08, 0.35, z]}>
        <boxGeometry args={[0.18, 0.7, Math.max(0.2, depth - 0.2)]} />
        <meshStandardMaterial color="#b89878" roughness={0.6} metalness={0.15} />
      </mesh>
      <mesh position={[x + side * 0.06, 1.35, z]}>
        <boxGeometry args={[0.14, 1.4, Math.max(0.2, depth - 0.35)]} />
        <meshStandardMaterial map={wallMap} roughness={0.58} metalness={0.10} />
      </mesh>
      <mesh position={[x + side * 0.08, 2.1, z]}>
        <boxGeometry args={[0.16, 0.14, Math.max(0.2, depth - 0.28)]} />
        <meshStandardMaterial color="#c8a88b" roughness={0.72} metalness={0.2} />
      </mesh>
      <mesh position={[x + side * 0.04, 5.4, z]}>
        <boxGeometry args={[0.1, 4.8, Math.max(0.2, depth - 0.4)]} />
        <meshStandardMaterial map={wallMap} roughness={0.58} metalness={0.10} />
      </mesh>
      <mesh position={[x + side * 0.1, 9.35, z]}>
        <boxGeometry args={[0.22, 0.3, depth]} />
        <meshStandardMaterial color="#9b6b4d" roughness={0.65} metalness={0.2} />
      </mesh>
      <mesh position={[x + side * 0.08, 8.2, z]}>
        <boxGeometry args={[0.12, 0.08, Math.max(0.2, depth - 0.3)]} />
        <meshStandardMaterial color="#b89878" roughness={0.7} metalness={0.18} />
      </mesh>
    </group>
  );
}

/** Palette for the hanging banners: alternating oxblood and deep indigo houses. */
const BANNER_CLOTHS: [string, string][] = [
  ["#5d1620", "#7c2130"],
  ["#1d2450", "#2c3670"],
  ["#4a2412", "#6b3a1d"],
  ["#173328", "#22513d"],
];

function WallBanner({ side, z, variant }: { side: -1 | 1; z: number; variant: number }) {
  const [field, accent] = BANNER_CLOTHS[Math.abs(variant) % BANNER_CLOTHS.length];
  const cloth = useMemo(() => bannerTexture(field, accent), [field, accent]);
  // The surface a visitor actually sees at a pier is NOT the gallery wall. Each
  // topic room's entrance spandrel stands 9.5m tall at |x| = 12.12 and is 0.38
  // thick, and the spandrels of the two rooms either side of a pier meet across it,
  // so the face presented to the hall is at |x| = 11.93 -- a good 0.4 inboard of
  // the gallery wall behind it. Hanging the banners off the wall put them inside
  // that spandrel, where nothing of them showed at all. The sconces resolve the
  // same way: their backplates are buried and only the arm and flame reach past.
  const x = side * 11.88;

  return (
    <group position={[x, 0, z]} rotation-y={side < 0 ? Math.PI / 2 : -Math.PI / 2}>
      {/* Gilded rod, with finials past each end of the cloth. Set a touch proud of
          the cloth so the banner reads as hanging from it. */}
      <mesh position={[0, 8.98, 0.05]} rotation-z={Math.PI / 2}>
        <cylinderGeometry args={[0.045, 0.045, 2.32, 10]} />
        <meshStandardMaterial color="#d4af37" roughness={0.28} metalness={0.8} />
      </mesh>
      {[-1.16, 1.16].map((fx) => (
        <mesh key={`finial-${fx}`} position={[fx, 8.98, 0.05]}>
          <sphereGeometry args={[0.075, 12, 12]} />
          <meshStandardMaterial color="#e2c469" roughness={0.24} metalness={0.86} />
        </mesh>
      ))}
      {/* The cloth. Transparent because the swallowtail hem is cut in the alpha
          channel rather than in geometry, and lit from both faces so it does not
          go black when the visitor walks past and sees it at an angle. */}
      <mesh position={[0, 7.06, 0]}>
        <planeGeometry args={[2.0, 3.66]} />
        <meshStandardMaterial
          map={cloth}
          transparent
          alphaTest={0.35}
          roughness={0.92}
          metalness={0.04}
          side={DoubleSide}
        />
      </mesh>
    </group>
  );
}

function FrontWall({ z }: { z: number }) {
  const doorWood = useMemo(() => woodTexture(2, 4), []);
  const wallMap = useMemo(() => galleryWallTexture(2, 1), []);

  return (
    <group>
      {/* 1. Flanking solid marble facade walls reaching full 9.5m height */}
      <mesh position={[-8.15, 4.75, z]}>
        <boxGeometry args={[8.7, 9.5, 0.4]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[8.15, 4.75, z]}>
        <boxGeometry args={[8.7, 9.5, 0.4]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>

      {/* 2. Upper Attic Wall above the doorway up to 9.5m ceiling */}
      <mesh position={[0, 8.45, z]}>
        <boxGeometry args={[7.8, 2.1, 0.4]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>

      {/* 3. Classical Grand Portal Pilasters / Door Jambs */}
      {[-3.75, 3.75].map((px) => (
        <group key={`front-pilaster-${px}`}>
          {/* Main vertical stone jamb */}
          <mesh position={[px, 3.7, z - 0.08]}>
            <boxGeometry args={[0.52, 7.4, 0.46]} />
            <meshStandardMaterial color="#ebdcc9" roughness={0.65} metalness={0.08} />
          </mesh>
          {/* Gilded base plinth */}
          <mesh position={[px, 0.15, z - 0.1]}>
            <boxGeometry args={[0.60, 0.3, 0.5]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
          {/* Sculpted Capital */}
          <mesh position={[px, 7.32, z - 0.1]}>
            <boxGeometry args={[0.62, 0.22, 0.52]} />
            <meshStandardMaterial color="#e5d5c0" roughness={0.6} />
          </mesh>
          <mesh position={[px, 7.42, z - 0.1]}>
            <boxGeometry args={[0.64, 0.03, 0.54]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
        </group>
      ))}

      {/* 4. Grand Monumental Stone Lintel & Gilded Architrave Frieze */}
      {/* Stone lintel beam spanning across the top of the doors */}
      <mesh position={[0, 7.35, z - 0.08]}>
        <boxGeometry args={[7.9, 0.48, 0.48]} />
        <meshStandardMaterial color="#ebdcc9" roughness={0.65} metalness={0.08} />
      </mesh>
      {/* Gilded moulding trim below lintel */}
      <mesh position={[0, 7.12, z - 0.08]}>
        <boxGeometry args={[7.5, 0.05, 0.46]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>
      {/* Gilded classical cornice pediment above lintel */}
      <mesh position={[0, 7.62, z - 0.1]}>
        <boxGeometry args={[8.1, 0.14, 0.54]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>

      {/* 5. Monumental Carved Palace Double Doors */}
      {/* Left Door Leaf */}
      <mesh position={[-1.75, 3.55, z + 0.02]}>
        <boxGeometry args={[3.45, 7.05, 0.14]} />
        <meshStandardMaterial map={doorWood} color="#3d2215" roughness={0.48} metalness={0.15} />
      </mesh>
      {/* Right Door Leaf */}
      <mesh position={[1.75, 3.55, z + 0.02]}>
        <boxGeometry args={[3.45, 7.05, 0.14]} />
        <meshStandardMaterial map={doorWood} color="#3d2215" roughness={0.48} metalness={0.15} />
      </mesh>

      {/* Door Panelled Bevel Insets (Left & Right) */}
      {[-1.75, 1.75].map((dx, di) => (
        <group key={`door-panels-${di}`}>
          {/* Upper large panel */}
          <mesh position={[dx, 4.8, z - 0.06]}>
            <boxGeometry args={[2.7, 3.2, 0.02]} />
            <meshStandardMaterial color="#2d170c" roughness={0.55} />
          </mesh>
          <mesh position={[dx, 4.8, z - 0.07]}>
            <boxGeometry args={[2.55, 3.05, 0.01]} />
            <meshStandardMaterial color="#d4af37" roughness={0.28} metalness={0.72} />
          </mesh>
          {/* Lower panel */}
          <mesh position={[dx, 1.9, z - 0.06]}>
            <boxGeometry args={[2.7, 2.2, 0.02]} />
            <meshStandardMaterial color="#2d170c" roughness={0.55} />
          </mesh>
          <mesh position={[dx, 1.9, z - 0.07]}>
            <boxGeometry args={[2.55, 2.05, 0.01]} />
            <meshStandardMaterial color="#d4af37" roughness={0.28} metalness={0.72} />
          </mesh>
        </group>
      ))}

      {/* Door Centre Bevel Stile & Gilded Brass Studs */}
      <mesh position={[0, 3.55, z - 0.06]}>
        <boxGeometry args={[0.12, 7.05, 0.08]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>
      {/* Gilded Door Handles / Knockers */}
      {[-0.45, 0.45].map((hx) => (
        <group key={`door-handle-${hx}`} position={[hx, 3.2, z - 0.09]}>
          <mesh rotation-x={Math.PI / 2}>
            <cylinderGeometry args={[0.06, 0.08, 0.06, 16]} />
            <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.85} />
          </mesh>
          <mesh position={[0, -0.15, 0.04]}>
            <torusGeometry args={[0.12, 0.022, 10, 24]} />
            <meshStandardMaterial color="#d4af37" roughness={0.2} metalness={0.88} />
          </mesh>
        </group>
      ))}

      {/* 6. The entrance library. Everything above stops at the door surround, and
             either side of it stood roughly nine metres of bare plaster running the
             full height of the hall -- the last blank wall in the palace, and the
             one a visitor faces every time they turn round. It is furnished as the
             counterpart to the Imperial Archive at the far end, so the gallery is
             book-lined at both ends rather than trailing off at the door. */}
      <EntranceLibrary z={z} />
    </group>
  );
}

/**
 * Bookcase wings, torcheres and an overdoor cartouche for the entrance wall.
 *
 * The casework is the same build as the Imperial Archive's flanking wings so the
 * two ends of the hall read as one library, but every case is turned to face back
 * down the gallery: the archive stands at the low-z end and pushes its shelves
 * toward +z, while this wall stands at the high-z end and has to push them the
 * other way. That is the whole reason for the half-turn on each wing -- without it
 * the shelves and every book on them would be buried in the wall.
 */
function EntranceLibrary({ z }: { z: number }) {
  const grain = useMemo(() => woodTexture(1, 2), []);
  const grainWide = useMemo(() => woodTexture(2, 1), []);

  return (
    <group>
      {/* Flanking bookcase wings. Held to the archive's 6.4m case width rather than
          stretched to fill the bay: the book instancing is laid out for that width,
          and a wider case would frame the same run of spines with a metre of empty
          shelf at each end. The plaster left over at either side reads as the
          corner return. */}
      {[-8.15, 8.15].map((bx, bi) => (
        <group key={`entrance-wing-${bi}`}>
          <group position={[bx, 0, z - 0.25]} rotation-y={Math.PI}>
            <mesh position={[0, 4.0, 0]}>
              <boxGeometry args={[6.4, 8.0, 0.48]} />
              <meshStandardMaterial map={grain} color="#54331f" roughness={0.65} metalness={0.1} />
            </mesh>
            <mesh position={[0, 4.0, 0.04]}>
              <boxGeometry args={[6.0, 7.6, 0.04]} />
              <meshStandardMaterial map={grain} color="#351f12" roughness={0.82} />
            </mesh>
            {/* Shelf heights match MonumentalBooks' non-centre layout exactly; the
                books are placed against these numbers, not derived from them. */}
            {[6.6, 5.2, 3.8, 2.4, 1.0].map((sy, si) => (
              <group key={`entrance-shelf-${bi}-${si}`}>
                <mesh position={[0, sy, 0.28]}>
                  <boxGeometry args={[5.95, 0.11, 0.50]} />
                  <meshStandardMaterial map={grainWide} color="#75482b" roughness={0.68} />
                </mesh>
                <mesh position={[0, sy - 0.05, 0.29]}>
                  <boxGeometry args={[5.95, 0.035, 0.035]} />
                  <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
                </mesh>
              </group>
            ))}
            <mesh position={[0, 8.12, 0.12]}>
              <boxGeometry args={[6.6, 0.24, 0.56]} />
              <meshStandardMaterial map={grainWide} color="#6d4227" roughness={0.65} />
            </mesh>
            <mesh position={[0, 8.28, 0.14]}>
              <boxGeometry args={[6.7, 0.08, 0.60]} />
              <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
            </mesh>
            <MonumentalBooks isCenter={false} />
          </group>
          <ContactShadow position={[bx, 0.112, z - 0.72]} radius={3.5} stretch={0.24} opacity={0.46} />
        </group>
      ))}

      {/* Slim pilasters closing the outer edge of each bay. The bookcase is 6.4
          wide in an 8.7 bay, which leaves a strip of plaster at the corner that
          reads as unfinished rather than as breathing room. A pilaster in the door
          surround's own vocabulary turns it into the frame of the case. Only the
          outer edge needs one: the portal jamb already frames the inner side. */}
      {[-11.78, 11.78].map((px, pi) => (
        <group key={`entrance-pilaster-${pi}`}>
          <mesh position={[px, 4.25, z - 0.28]}>
            <boxGeometry args={[0.56, 8.5, 0.34]} />
            <meshStandardMaterial color="#ebdcc9" roughness={0.65} metalness={0.08} />
          </mesh>
          <mesh position={[px, 0.16, z - 0.31]}>
            <boxGeometry args={[0.64, 0.32, 0.4]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
          <mesh position={[px, 8.42, z - 0.31]}>
            <boxGeometry args={[0.66, 0.2, 0.4]} />
            <meshStandardMaterial color="#e5d5c0" roughness={0.6} />
          </mesh>
          <mesh position={[px, 8.55, z - 0.31]}>
            <boxGeometry args={[0.68, 0.05, 0.42]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
        </group>
      ))}

      {/* Standing torcheres either side of the portal. The wings furnish the wall
          but all of it sits above shoulder height; these put something at eye level
          in the space a visitor actually walks through, and give the doors a lit
          approach rather than a dark one. Set tight to the wall, clear of both the
          stair balustrades and the reach of the collision boundary. */}
      {[-4.62, 4.62].map((tx, ti) => (
        <group key={`torchere-${ti}`} position={[tx, 0, z - 0.62]}>
          <mesh position-y={0.09}>
            <cylinderGeometry args={[0.34, 0.44, 0.18, 20]} />
            <meshStandardMaterial color="#ebdcc9" roughness={0.5} metalness={0.08} />
          </mesh>
          <mesh position-y={0.2}>
            <cylinderGeometry args={[0.26, 0.34, 0.05, 20]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.8} />
          </mesh>
          <mesh position-y={1.5}>
            <cylinderGeometry args={[0.07, 0.1, 2.6, 14]} />
            <meshStandardMaterial color="#e5d5c0" roughness={0.55} metalness={0.1} />
          </mesh>
          {/* Knop, to break the shaft the way a turned stand would. */}
          <mesh position-y={1.35}>
            <sphereGeometry args={[0.13, 14, 12]} />
            <meshStandardMaterial color="#d4af37" roughness={0.24} metalness={0.84} />
          </mesh>
          {/* Fire bowl */}
          <mesh position-y={2.95}>
            <cylinderGeometry args={[0.36, 0.14, 0.32, 20]} />
            <meshStandardMaterial color="#d4af37" roughness={0.26} metalness={0.82} />
          </mesh>
          <mesh position-y={3.11}>
            <cylinderGeometry args={[0.37, 0.37, 0.04, 20]} />
            <meshStandardMaterial color="#e2c469" roughness={0.22} metalness={0.88} />
          </mesh>
          {/* Flames. Unmapped for tone, like every other fire in the palace, so the
              core clips to white instead of rolling off to cream. */}
          <TorchereFlames seed={ti * 3.7} />
          <ContactShadow position={[0, 0.112, 0]} radius={0.85} opacity={0.5} />
        </group>
      ))}

      {/* Overdoor cartouche, filling the attic panel above the lintel. Carries the
          same eight-pointed device as the hall runner and the banners rather than a
          name, so it stays correct whatever the vault is called. */}
      <group position={[0, 8.45, z - 0.23]} rotation-y={Math.PI}>
        <mesh>
          <boxGeometry args={[3.5, 1.12, 0.05]} />
          <meshStandardMaterial color="#d4af37" roughness={0.24} metalness={0.82} />
        </mesh>
        <mesh position-z={0.032}>
          <boxGeometry args={[3.28, 0.92, 0.02]} />
          <meshStandardMaterial color="#120c08" roughness={0.42} metalness={0.15} />
        </mesh>
        {/* Eight points, built from four crossed bars: cheaper than a lathed star
            and indistinguishable at the distance it is read from. */}
        {[0, 1, 2, 3].map((arm) => (
          <mesh key={`cartouche-arm-${arm}`} position-z={0.05} rotation-z={(arm * Math.PI) / 4}>
            <boxGeometry args={[0.82, 0.1, 0.02]} />
            <meshStandardMaterial color="#e2c469" roughness={0.22} metalness={0.86} />
          </mesh>
        ))}
        <mesh position-z={0.07}>
          <sphereGeometry args={[0.1, 16, 14]} />
          <meshStandardMaterial color="#f3dc9d" roughness={0.2} metalness={0.9} />
        </mesh>
        {/* Swags either side, so the panel is not one device floating in a field. */}
        {[-1.28, 1.28].map((sx) => (
          <mesh key={`cartouche-swag-${sx}`} position={[sx, 0, 0.05]} rotation-x={Math.PI / 2}>
            <torusGeometry args={[0.26, 0.028, 8, 22]} />
            <meshStandardMaterial color="#d4af37" roughness={0.26} metalness={0.8} />
          </mesh>
        ))}
      </group>

      {/* One warm lamp per side, sited between the torchere and its bookcase so it
          serves both. The archive at the far end carries three; matching that here
          would put six more point lights into a scene that already runs fifteen,
          and every one of them costs on every lit fragment in the hall. */}
      {[-6.4, 6.4].map((lx, li) => (
        <FlickerLight
          key={`entrance-lamp-${li}`}
          position={[lx, 4.4, z - 1.9]}
          color="#ffdda2"
          intensity={3.1}
          distance={15}
          seed={li * 4.3 + 1.1}
          amount={0.09}
        />
      ))}
    </group>
  );
}

/**
 * The cluster of flames in a torchere bowl, each on its own phase.
 *
 * Three separate cones rather than one: a single flame at this scale reads as a
 * lamp bulb, and it is the disagreement between them that makes it read as fire.
 */
function TorchereFlames({ seed }: { seed: number }) {
  const group = useRef<Group>(null);
  const flames = useMemo(
    () => [
      { x: 0, z: 0, scale: 1.0, phase: seed },
      { x: 0.13, z: 0.08, scale: 0.72, phase: seed + 2.1 },
      { x: -0.12, z: -0.07, scale: 0.66, phase: seed + 4.3 },
    ],
    [seed],
  );

  useFrame(({ clock }) => {
    const node = group.current;
    if (!node) return;
    const t = clock.getElapsedTime();
    node.children.forEach((child, index) => {
      const flame = flames[index % flames.length];
      const flicker = 1 + Math.sin(t * 8.1 + flame.phase) * 0.16
        + Math.sin(t * 3.4 + flame.phase * 1.7) * 0.09;
      child.scale.set(
        flame.scale * flicker,
        flame.scale * (1.85 + (flicker - 1) * 2.4),
        flame.scale * flicker,
      );
    });
  });

  return (
    <>
      {/* Teardrops rather than cones. A cone lit by nothing is a flat triangle from
          every angle, which is exactly how the first attempt read; a sphere carries
          a silhouette that still curves once the tone mapping is off it, and it
          matches the flames on every other candle in the palace. */}
      <group ref={group} position-y={3.24}>
        {flames.map((flame, index) => (
          <mesh key={`torchere-flame-${index}`} position={[flame.x, 0.16, flame.z]}>
            <sphereGeometry args={[0.105, 12, 10]} />
            <meshBasicMaterial color="#fff0c0" toneMapped={false} />
          </mesh>
        ))}
      </group>
      <mesh position-y={3.42}>
        <sphereGeometry args={[0.27, 12, 10]} />
        <meshBasicMaterial
          color="#ff9c2e"
          transparent
          opacity={0.3}
          blending={AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
      <GlowPool position={[0, 0.118, 0]} radius={1.5} opacity={0.2} />
    </>
  );
}

function BackWall({ z, hasEndRoom }: { z: number; hasEndRoom: boolean }) {
  const grain = useMemo(() => woodTexture(1, 2), []);
  const grainWide = useMemo(() => woodTexture(2, 1), []);
  const wallMap = useMemo(() => galleryWallTexture(6, 1), []);

  if (!hasEndRoom) {
    return (
      <group>
        {/* Full 9.5m height marble backing wall */}
        <mesh position={[0, 4.75, z]}>
          <boxGeometry args={[25.2, 9.5, 0.4]} />
          <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
        </mesh>
        {/* Continuous gilded top cornice */}
        <mesh position={[0, 9.35, z + 0.15]}>
          <boxGeometry args={[24.8, 0.3, 0.22]} />
          <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
        </mesh>

        {/* === MONUMENTAL END-OF-HALL PALATIAL ARCHIVE LIBRARY === */}
        {/* 1. Center Grand Archive Bay (width 8.8m, height 8.6m) */}
        <group position={[0, 0, z + 0.3]}>
          {/* Main Walnut Case */}
          <mesh position={[0, 4.3, 0]}>
            <boxGeometry args={[8.8, 8.6, 0.52]} />
            <meshStandardMaterial map={grain} color="#54331f" roughness={0.65} metalness={0.1} />
          </mesh>
          {/* Dark Recessed Backing */}
          <mesh position={[0, 4.3, 0.05]}>
            <boxGeometry args={[8.4, 8.2, 0.04]} />
            <meshStandardMaterial map={grain} color="#351f12" roughness={0.82} />
          </mesh>

          {/* 6 Shelves in Center Bay */}
          {[7.1, 5.8, 4.5, 3.2, 1.9, 0.6].map((sy, si) => (
            <group key={`center-shelf-${si}`}>
              <mesh position={[0, sy, 0.32]}>
                <boxGeometry args={[8.35, 0.12, 0.56]} />
                <meshStandardMaterial map={grainWide} color="#75482b" roughness={0.68} />
              </mesh>
              <mesh position={[0, sy - 0.06, 0.33]}>
                <boxGeometry args={[8.35, 0.04, 0.04]} />
                <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
              </mesh>
              {/* Brass shelf index tags */}
              {[-3.0, 0, 3.0].map((tx, ti) => (
                <mesh key={`center-tag-${si}-${ti}`} position={[tx, sy + 0.16, 0.34]}>
                  <boxGeometry args={[0.42, 0.16, 0.02]} />
                  <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.85} />
                </mesh>
              ))}
            </group>
          ))}

          {/* Top Monumental Pediment & Classical Crown */}
          <mesh position={[0, 8.72, 0.15]}>
            <boxGeometry args={[9.1, 0.28, 0.62]} />
            <meshStandardMaterial map={grainWide} color="#6d4227" roughness={0.65} />
          </mesh>
          <mesh position={[0, 8.92, 0.18]}>
            <boxGeometry args={[9.2, 0.12, 0.66]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>

          {/* Royal Archive Crest Plaque */}
          <group position={[0, 9.15, 0.22]}>
            <mesh>
              <boxGeometry args={[4.2, 0.52, 0.04]} />
              <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.82} />
            </mesh>
            <mesh position-z={0.025}>
              <boxGeometry args={[4.0, 0.38, 0.01]} />
              <meshStandardMaterial color="#100b08" roughness={0.4} />
            </mesh>
            <Text position={[0, 0, 0.04]} fontSize={0.18} color="#fff8eb" anchorX="center" anchorY="middle" fontWeight={700} letterSpacing={0.12}>
              IMPERIAL ARCHIVE
            </Text>
          </group>

          {/* Polished Brass Library Ladder */}
          <group position={[2.8, 4.1, 0.45]}>
            {/* Left & right brass ladder rails */}
            {[-0.32, 0.32].map((lx, li) => (
              <mesh key={`ladder-rail-${li}`} position={[lx, 0, 0]}>
                <cylinderGeometry args={[0.022, 0.022, 8.0, 12]} />
                <meshStandardMaterial color="#d4af37" roughness={0.2} metalness={0.85} />
              </mesh>
            ))}
            {/* Ladder rungs */}
            {Array.from({ length: 14 }).map((_, ri) => (
              <mesh key={`rung-${ri}`} position={[0, -3.7 + ri * 0.56, 0]} rotation-z={Math.PI / 2}>
                <cylinderGeometry args={[0.016, 0.016, 0.64, 10]} />
                <meshStandardMaterial color="#d4af37" roughness={0.2} metalness={0.85} />
              </mesh>
            ))}
          </group>

          {/* Books in Center Bay */}
          <MonumentalBooks isCenter />
        </group>

        {/* 2. Left & Right Flanking Bookcase Wings (width 6.4m each) */}
        {[-7.8, 7.8].map((bx, bi) => (
          <group key={`wing-${bi}`} position={[bx, 0, z + 0.25]}>
            {/* Bookcase frame */}
            <mesh position={[0, 4.0, 0]}>
              <boxGeometry args={[6.4, 8.0, 0.48]} />
              <meshStandardMaterial map={grain} color="#54331f" roughness={0.65} metalness={0.1} />
            </mesh>
            <mesh position={[0, 4.0, 0.04]}>
              <boxGeometry args={[6.0, 7.6, 0.04]} />
              <meshStandardMaterial map={grain} color="#351f12" roughness={0.82} />
            </mesh>
            {/* 5 Shelves */}
            {[6.6, 5.2, 3.8, 2.4, 1.0].map((sy, si) => (
              <group key={`wing-shelf-${bi}-${si}`}>
                <mesh position={[0, sy, 0.28]}>
                  <boxGeometry args={[5.95, 0.11, 0.50]} />
                  <meshStandardMaterial map={grainWide} color="#75482b" roughness={0.68} />
                </mesh>
                <mesh position={[0, sy - 0.05, 0.29]}>
                  <boxGeometry args={[5.95, 0.035, 0.035]} />
                  <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
                </mesh>
              </group>
            ))}
            {/* Top moulding */}
            <mesh position={[0, 8.12, 0.12]}>
              <boxGeometry args={[6.6, 0.24, 0.56]} />
              <meshStandardMaterial map={grainWide} color="#6d4227" roughness={0.65} />
            </mesh>
            <mesh position={[0, 8.28, 0.14]}>
              <boxGeometry args={[6.7, 0.08, 0.60]} />
              <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
            </mesh>

            <MonumentalBooks isCenter={false} />
          </group>
        ))}

        {/* Warm library gallery lights */}
        <pointLight position={[0, 7.8, z + 1.8]} color="#ffe0a8" intensity={4.5} distance={18} decay={2} />
        <pointLight position={[-7.8, 7.2, z + 1.6]} color="#ffd494" intensity={3.2} distance={14} decay={2} />
        <pointLight position={[7.8, 7.2, z + 1.6]} color="#ffd494" intensity={3.2} distance={14} decay={2} />
      </group>
    );
  }

  // If there is an end room:
  return (
    <group>
      <mesh position={[-8.1, 4.75, z]}>
        <boxGeometry args={[8.8, 9.5, 0.4]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[8.1, 4.75, z]}>
        <boxGeometry args={[8.8, 9.5, 0.4]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[0, 8.45, z]}>
        <boxGeometry args={[7.4, 2.1, 0.4]} />
        <meshStandardMaterial color="#dfcbb7" roughness={0.85} />
      </mesh>
      <mesh position={[0, 3.75, z - 0.18]} rotation-y={Math.PI}>
        <torusGeometry args={[3.6, 0.24, 10, 36, Math.PI]} />
        <meshStandardMaterial color="#8a5d3d" roughness={0.6} />
      </mesh>
    </group>
  );
}

function MonumentalBooks({ isCenter }: { isCenter: boolean }) {
  const batches = useMemo(() => {
    const booksByColor = BOOK_COLORS.map((): BookInstance[] => []);
    const accents: BookInstance[] = [];
    const shelfY = isCenter
      ? [7.1, 5.8, 4.5, 3.2, 1.9, 0.6]
      : [6.6, 5.2, 3.8, 2.4, 1.0];
    const columns = isCenter ? 18 : 13;
    const startX = isCenter ? -3.8 : -2.6;
    const colStep = isCenter ? 0.44 : 0.42;

    for (let shelfIdx = 0; shelfIdx < shelfY.length; shelfIdx += 1) {
      const sy = shelfY[shelfIdx];
      for (let col = 0; col < columns; col += 1) {
        const index = shelfIdx * columns + col;
        const heightVar = ((col * 3 + shelfIdx) % 5) * 0.06;
        const height = 0.72 + heightVar;
        const lean = (col + shelfIdx) % 7 === 0 ? 0.06 : 0;
        const x = startX + col * colStep;
        const y = sy + 0.06 + height / 2;
        const colorIdx = (index + shelfIdx * 2) % BOOK_COLORS.length;

        booksByColor[colorIdx].push({
          x,
          y,
          z: 0.30,
          width: 0.33,
          height,
          depth: 0.26,
          lean,
        });

        if (index % 2 === 0) {
          accents.push({
            x,
            y: y + 0.10,
            z: 0.44,
            width: 0.25,
            height: 0.08,
            depth: 0.02,
            lean,
          });
        }
      }
    }
    return { booksByColor, accents };
  }, [isCenter]);

  return (
    <>
      {batches.booksByColor.map((books, index) => (
        <BookMeshBatch
          key={`monumental-book-${isCenter ? "c" : "w"}-${index}`}
          books={books}
          color={BOOK_COLORS[index]}
          roughness={0.75}
        />
      ))}
      <BookMeshBatch
        books={batches.accents}
        color="#d4af37"
        roughness={0.25}
        metalness={0.82}
      />
    </>
  );
}

function GrandStair({ position }: { position: [number, number, number] }) {
  const tread = useMemo(() => marbleTrimTexture(3, 1), []);

  return (
    <group position={position}>
      {/* Tiered Marble Steps */}
      {[0, 1, 2, 3].map((step) => (
        <group key={step}>
          <mesh position={[0, 0.1 + step * 0.12, step * 0.5]}>
            <boxGeometry args={[7.6 - step * 0.35, 0.24, 1.05]} />
            <meshStandardMaterial
              map={tread}
              color={step % 2 ? "#e4d3bf" : "#f3e6d5"}
              roughness={0.55}
              metalness={0.1}
            />
          </mesh>
          <mesh position={[0, 0.02 + step * 0.12, step * 0.5 - 0.52]}>
            <boxGeometry args={[7.6 - step * 0.35, 0.22, 0.06]} />
            <meshStandardMaterial color="#c4ad94" roughness={0.8} />
          </mesh>
        </group>
      ))}

      {/* Sculpted Classical Marble Balustrades */}
      {[-3.7, 3.7].map((bx) => (
        <group key={`balustrade-${bx}`}>
          {/* Main solid marble balustrade parapet */}
          <mesh position={[bx, 0.55, 0.8]}>
            <boxGeometry args={[0.26, 0.88, 2.3]} />
            <meshStandardMaterial color="#ebdcc9" roughness={0.65} />
          </mesh>
          {/* Sculpted Handrail Capping */}
          <mesh position={[bx, 1.02, 0.8]}>
            <boxGeometry args={[0.34, 0.08, 2.38]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
          {/* Newel Posts at front & back of stairs */}
          {[-0.32, 1.92].map((nz, ni) => (
            <group key={`newel-${ni}`} position={[bx, 0.6, nz]}>
              <mesh>
                <boxGeometry args={[0.36, 1.1, 0.36]} />
                <meshStandardMaterial color="#e5d5c0" roughness={0.6} />
              </mesh>
              <mesh position-y={0.58}>
                <sphereGeometry args={[0.10, 16, 16]} />
                <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.85} />
              </mesh>
            </group>
          ))}
        </group>
      ))}
    </group>
  );
}

/* ========================================================================
   POLISHED CORINTHIAN COLUMN
   ======================================================================== */

function Column({
  position,
  radius,
  height,
}: {
  position: [number, number, number];
  radius: number;
  height: number;
}) {
  const R = radius;
  const shaftBottom = 0.36;
  const shaftTop = Math.max(shaftBottom + 0.5, height - 0.46);

  const rFoot = R * 0.98;
  const rShaftTop = R * 0.86;
  const rNeckTop = R * 0.88;
  const rBell = R * 1.34;

  return (
    <group position={position}>
      {/* === MONOLITHIC CIRCULAR PLINTH & ATTIC BASE === */}
      {/* 1. Sculpted circular marble plinth */}
      <mesh position-y={0.10}>
        <cylinderGeometry args={[R * 1.36, R * 1.46, 0.20, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#eee2d3" roughness={0.52} metalness={0.08} />
      </mesh>
      {/* 2. Sculpted Attic torus base */}
      <mesh position-y={0.24}>
        <cylinderGeometry args={[R * 1.14, R * 1.36, 0.12, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#ebdccb" roughness={0.55} metalness={0.06} />
      </mesh>
      {/* 3. Polished gold collar ring connecting base to shaft */}
      <mesh position-y={0.33}>
        <cylinderGeometry args={[rFoot, R * 1.14, 0.04, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>

      {/* === FLUTED IVORY MARBLE SHAFT === */}
      <mesh position-y={(shaftBottom + shaftTop) / 2}>
        <cylinderGeometry
          args={[rShaftTop, rFoot, shaftTop - shaftBottom, COLUMN_SEGMENTS]}
        />
        <meshStandardMaterial color="#f7efe4" roughness={0.48} metalness={0.08} />
      </mesh>

      {/* === SEAMLESS CIRCULAR CORINTHIAN CAPITAL & CROWN === */}
      {/* 1. Gilded necking collar */}
      <mesh position-y={shaftTop + 0.03}>
        <cylinderGeometry args={[rNeckTop, rShaftTop, 0.06, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>
      {/* 2. Sculpted Acanthus Bell */}
      <mesh position-y={shaftTop + 0.18}>
        <cylinderGeometry args={[rBell, rNeckTop, 0.24, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#eee0cf" roughness={0.52} metalness={0.1} />
      </mesh>
      {/* 3. Echinus gold moulding ring */}
      <mesh position-y={shaftTop + 0.32}>
        <cylinderGeometry args={[R * 1.44, rBell, 0.06, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>
      {/* 4. Round Corinthian abacus slab */}
      <mesh position-y={shaftTop + 0.39}>
        <cylinderGeometry args={[R * 1.5, R * 1.44, 0.08, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#f4ece1" roughness={0.48} metalness={0.1} />
      </mesh>
      {/* 5. Gilded crown rim */}
      <mesh position-y={shaftTop + 0.44}>
        <cylinderGeometry args={[R * 1.54, R * 1.54, 0.02, COLUMN_SEGMENTS]} />
        <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.82} />
      </mesh>
    </group>
  );
}
function WallSconce({
  position,
  rotationY,
  seed = 0,
}: {
  position: [number, number, number];
  rotationY: number;
  /** Decorrelates this lamp's flicker from its neighbours down the hall. */
  seed?: number;
}) {
  return (
    <group position={position} rotation-y={rotationY}>
      <mesh position={[0, 0, 0.06]}>
        <boxGeometry args={[0.28, 0.75, 0.1]} />
        <meshStandardMaterial color="#8a6448" metalness={0.55} roughness={0.4} />
      </mesh>
      <mesh position={[0, -0.05, 0.22]}>
        <boxGeometry args={[0.1, 0.1, 0.28]} />
        <meshStandardMaterial color="#9b714d" metalness={0.5} roughness={0.4} />
      </mesh>
      <mesh position={[0, 0.08, 0.32]}>
        <cylinderGeometry args={[0.1, 0.14, 0.18, 12]} />
        <meshStandardMaterial color="#b8885a" metalness={0.45} roughness={0.4} />
      </mesh>
      {/* The flame core and its inner white are held out of tone mapping. ACES
          rolls a bright emissive off toward grey, which is right for lit stone and
          wrong for a flame: it turned every fire in the palace into a dull cream
          dot. Unmapped, they clip to white and read as actual light. */}
      <mesh position={[0, 0.32, 0.32]}>
        <sphereGeometry args={[0.1, 10, 10]} />
        <meshBasicMaterial color="#ffe8b8" toneMapped={false} />
      </mesh>
      <mesh position={[0, 0.3, 0.32]}>
        <sphereGeometry args={[0.06, 8, 8]} />
        <meshBasicMaterial color="#ffffff" toneMapped={false} />
      </mesh>
      <FlickerLight
        position={[0, 0.35, 0.45]}
        color="#ffd899"
        intensity={2.4}
        distance={11}
        seed={seed}
        amount={0.2}
      />
      <mesh position={[0, 0.32, 0.35]}>
        <sphereGeometry args={[0.18, 8, 8]} />
        <meshBasicMaterial color="#ffd899" transparent opacity={0.15} />
      </mesh>
      {/* Halo bloom standing in for the glare a real flame throws, and the short
          cone of haze the sconce casts down the wall face. */}
      <GlowPool position={[0, 0.33, 0.4]} radius={0.85} opacity={0.42} vertical rotationY={0} />
      <LightShaft
        position={[0, 0.3, 0.42]}
        width={2.1}
        height={3.2}
        color="#ffca82"
        opacity={0.16}
      />
    </group>
  );
}



function RoomFloatingCandles({ roomId }: { roomId: number | string }) {
  const candles = useMemo(() => {
    const list: FloatingCandle[] = [];
    const count = 28;
    let s = typeof roomId === "number" ? (roomId + 1) * 7331 : 8821;
    const rng = () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };

    for (let i = 0; i < count; i++) {
      const x = (rng() - 0.5) * 8.6;
      const baseY = 7.4 + rng() * 1.4; // High up under the 9.5m starry ceiling
      const z = (rng() - 0.5) * 7.2;
      const scale = 0.68 + rng() * 0.32;
      const phase = rng() * Math.PI * 2;
      const speed = 0.7 + rng() * 0.7;
      list.push({ x, baseY, z, scale, phase, speed });
    }
    return list;
  }, [roomId]);

  const candleMeshRef = useRef<InstancedMesh>(null);
  const flameMeshRef = useRef<InstancedMesh>(null);
  const haloMeshRef = useRef<InstancedMesh>(null);
  const dummy = useMemo(() => new Object3D(), []);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    const candleMesh = candleMeshRef.current;
    const flameMesh = flameMeshRef.current;
    const haloMesh = haloMeshRef.current;
    if (!candleMesh || !flameMesh || !haloMesh) return;

    candles.forEach((c, i) => {
      const y = c.baseY + Math.sin(t * c.speed + c.phase) * 0.08;
      const flicker = 1 + Math.sin(t * 7.4 + c.phase * 3.1) * 0.13
        + Math.sin(t * 3.1 + c.phase) * 0.07;

      dummy.position.set(c.x, y, c.z);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.setScalar(c.scale);
      dummy.updateMatrix();
      candleMesh.setMatrixAt(i, dummy.matrix);

      dummy.position.set(c.x, y + 0.25 * c.scale, c.z);
      dummy.scale.set(c.scale * flicker, c.scale * (1.35 + (flicker - 1) * 1.6), c.scale * flicker);
      dummy.updateMatrix();
      flameMesh.setMatrixAt(i, dummy.matrix);

      dummy.position.set(c.x, y + 0.25 * c.scale, c.z);
      dummy.scale.setScalar(c.scale * flicker);
      dummy.updateMatrix();
      haloMesh.setMatrixAt(i, dummy.matrix);
    });

    candleMesh.instanceMatrix.needsUpdate = true;
    flameMesh.instanceMatrix.needsUpdate = true;
    haloMesh.instanceMatrix.needsUpdate = true;
  });

  return (
    <group>
      <instancedMesh ref={candleMeshRef} args={[undefined, undefined, candles.length]}>
        <cylinderGeometry args={[0.04, 0.048, 0.40, 8]} />
        <meshStandardMaterial color="#fff5e4" roughness={0.4} />
      </instancedMesh>
      <instancedMesh ref={flameMeshRef} args={[undefined, undefined, candles.length]}>
        <sphereGeometry args={[0.065, 8, 6]} />
        <meshBasicMaterial color="#fff0c0" toneMapped={false} />
      </instancedMesh>
      <instancedMesh ref={haloMeshRef} args={[undefined, undefined, candles.length]}>
        <sphereGeometry args={[0.13, 8, 6]} />
        <meshBasicMaterial
          color="#ffab45"
          transparent
          opacity={0.34}
          blending={AdditiveBlending}
          depthWrite={false}
          toneMapped={false}
        />
      </instancedMesh>
    </group>
  );
}

function TopicRoom({
  room,
  onSelect,
  onEvidence,
  active = false,
  empty = false,
}: {
  room: PalaceRoom;
  onSelect: (room: PalaceRoom) => void;
  onEvidence: (room: PalaceRoom, source: PalaceRoomSource) => void;
  active?: boolean;
  /** Mirror filler for an odd room count: shell and bare board only. */
  empty?: boolean;
}) {
  const ref = useRef<Group>(null);
  const [hovered, setHovered] = useState(false);
  const accent = roomAccent(room);

  useEffect(() => {
    if (!hovered) return;
    document.body.style.cursor = "pointer";
    return () => {
      document.body.style.cursor = "";
    };
  }, [hovered]);

  const wall = "#f2e6d9";
  // Shared, generated once for the whole app: every room draws the same maps, so
  // preloading all six rooms costs one upload per surface rather than one per room.
  const floorMap = useMemo(() => roomFloorTexture(), []);
  const ceilingMap = useMemo(() => enchantedCeilingTexture(2, 2), []);
  const wallMapWide = useMemo(() => roomWallTexture(3), []);
  const wallMapSide = useMemo(() => roomWallTexture(3), []);

  return (
    <group
      ref={ref}
      position={[room.position.x, room.position.y, room.position.z]}
      rotation-y={room.position.rotation_y ?? 0}
      onPointerOver={(event) => {
        if (empty) return;
        event.stopPropagation();
        setHovered(true);
      }}
      onPointerOut={() => setHovered(false)}
      onClick={(event) => {
        if (empty) return;
        event.stopPropagation();
        onSelect(room);
      }}
    >
      {/* Shell surfaces are textured rather than built up from stacked boxes: the
          marble field with its brass border, the panelled wainscot and dado rail,
          and the coffered ceiling are all painted into their maps. That removes
          and the enchanted ceiling are all painted into their maps. That removes
          roughly twenty flat-coloured meshes per room and gives the surfaces real
          bevel shading instead of a single tone each. */}
      <mesh position-y={0.08}>
        <boxGeometry args={[12, 0.22, 10]} />
        <meshStandardMaterial color="#cbb69c" roughness={0.5} metalness={0.12} />
      </mesh>
      <mesh position={[0, 0.196, 0]} rotation-x={-Math.PI / 2}>
        <planeGeometry args={[11.7, 9.7]} />
        <meshStandardMaterial map={floorMap} roughness={0.34} metalness={0.16} />
      </mesh>

      {/* No study rug: the inlaid marble floor is the room's own surface. */}

            {/* Back wall */}
      <mesh position={[0, 4.75, -5]}>
        <boxGeometry args={[12, 9.5, 0.38]} />
        <meshStandardMaterial map={wallMapWide} roughness={0.52} metalness={0.12} />
      </mesh>

      {/* Side walls */}
      <mesh position={[-6, 4.75, 0]}>
        <boxGeometry args={[0.38, 9.5, 10]} />
        <meshStandardMaterial map={wallMapSide} roughness={0.52} metalness={0.12} />
      </mesh>
      <mesh position={[6, 4.75, 0]}>
        <boxGeometry args={[0.38, 9.5, 10]} />
        <meshStandardMaterial map={wallMapSide} roughness={0.52} metalness={0.12} />
      </mesh>

      {/* Outer midnight vault cap */}
      <mesh position={[0, 9.55, 0]}>
        <boxGeometry args={[12, 0.28, 10]} />
        <meshStandardMaterial color="#040612" roughness={0.95} />
      </mesh>
      {/* Enchanted Starry Night Sky Plane */}
      <mesh position={[0, 9.42, 0]} rotation-x={Math.PI / 2}>
        <planeGeometry args={[11.7, 9.7]} />
        <meshStandardMaterial
          map={ceilingMap}
          roughness={0.7}
          metalness={0.08}
          emissive="#0a1228"
          emissiveIntensity={0.65}
        />
      </mesh>
      {/* 3D Twinkling Stardust & Magical Starlight Sparkles */}
      <Sparkles
        position={[0, 9.15, 0]}
        scale={[10.5, 0.8, 8.5]}
        count={35}
        size={2.8}
        speed={0.3}
        color="#e3f0ff"
        opacity={0.85}
      />

      {/* Floating Enchanted Candles in Topic Room */}
      <RoomFloatingCandles roomId={room.cluster_id} />

      {/* Grand Library Bookcases spanning both side walls (replaces windows) */}
      <Bookshelf position={[-5.72, 2.4, 2.2]} rotation={[0, Math.PI / 2, 0]} />
      <Bookshelf position={[-5.72, 2.4, -1.8]} rotation={[0, Math.PI / 2, 0]} />
      <Bookshelf position={[5.72, 2.4, 2.2]} rotation={[0, -Math.PI / 2, 0]} />
      <Bookshelf position={[5.72, 2.4, -1.8]} rotation={[0, -Math.PI / 2, 0]} />
      {/* Casework meets the floor on a hard seam without these; long and narrow to
          follow the run of the shelving rather than pooling under its centre. */}
      {[
        [-5.5, 2.2], [-5.5, -1.8], [5.5, 2.2], [5.5, -1.8],
      ].map(([sx, sz]) => (
        <ContactShadow
          key={`case-shadow-${sx}-${sz}`}
          position={[sx, 0.202, sz]}
          radius={1.05}
          stretch={2.0}
          opacity={0.44}
        />
      ))}

      {/* A shaft of moonlight from the room's own enchanted ceiling, so a room does
          not feel like a sealed box after the open vault of the gallery. */}
      <LightShaft position={[-1.6, 9.2, -0.4]} width={5.6} height={8.9} color="#b6ccff" opacity={0.085} />
      {!empty && <RoomCrest room={room} accent={accent} active={active} />}
      <RoomEntrance room={room} empty={empty} />

      {/* No threshold path. It was an 11.5-unit tongue reaching from each room out
          past the middle of the gallery, and it sat above the runner, so it read as
          a slab laid across the carpet. The gallery floor already spans this ground,
          and the room floor overlaps it, so the walk in is continuous without it. */}

      <RoomImage
        url={room.image_url}
        videoUrl={room.video_url}
        playVideo={Boolean(room.video_url)}
        room={room}
        onSelect={onSelect}
        empty={empty}
      />
      {room.sources.slice(0, 4).map((source, index) => (
        <SourcePlinth
          key={`${source.document_id ?? ""}-${source.filename}-${source.page_num}`}
          index={index}
            source={source}
            room={room}
            onEvidence={onEvidence}
        />
      ))}
      {/* Cooler, brighter room light. The previous amber pair sat close to the walls
          and pushed the plaster toward scorched brown; a near-white key with a soft
          fill keeps the marble and panelling reading as pale stone. It breathes with
          the room's own candles, gently enough to stay a lit room rather than a
          flickering one. */}
      <FlickerLight
        position={[0, 5.6, 1.2]}
        intensity={4.9}
        distance={22}
        color="#fff3e2"
        seed={Number(room.cluster_id) * 1.9}
        amount={0.055}
      />

      {/* Warm spill through the doorway. The room reads as a lit interior seen from
          the gallery instead of a dark opening, which is what actually draws a
          visitor toward it. Kept low: the threshold is where the visitor stands, and
          a stronger pool reads as glare under their own feet rather than as light
          reaching in from the hall. */}
      <GlowPool position={[0, 0.215, 4.2]} radius={3.0} color="#ffd39a" opacity={0.11} />

      {/* No floating chunk badge over the arch: the room list already reports the
          source and page counts, and in-world it hovered detached above the lintel. */}
    </group>
  );
}

function Bookshelf({
  position,
  rotation,
}: {
  position: [number, number, number];
  rotation: [number, number, number];
}) {
  const grain = useMemo(() => woodTexture(1, 1), []);
  const grainTall = useMemo(() => woodTexture(1, 2), []);

  return (
    <group position={position} rotation={rotation}>
      {/* Outer Case Frame */}
      <mesh>
        <boxGeometry args={[3.6, 4.6, 0.42]} />
        <meshStandardMaterial map={grainTall} color="#b08a6a" roughness={0.68} />
      </mesh>
      {/* Recessed Backing Panel */}
      <mesh position={[0, 0, -0.06]}>
        <boxGeometry args={[3.4, 4.4, 0.04]} />
        <meshStandardMaterial map={grainTall} color="#6d4b34" roughness={0.85} />
      </mesh>
      {/* 4 Shelves */}
      {[1.6, 0.55, -0.5, -1.55].map((y) => (
        <group key={`shelf-${y}`}>
          <mesh position={[0, y, 0.22]}>
            <boxGeometry args={[3.35, 0.1, 0.44]} />
            <meshStandardMaterial map={grain} color="#a37f60" roughness={0.7} />
          </mesh>
          <mesh position={[0, y - 0.06, 0.44]}>
            <boxGeometry args={[3.35, 0.04, 0.04]} />
            <meshStandardMaterial color="#d4af37" roughness={0.3} metalness={0.7} />
          </mesh>
          {/* Brass index tag */}
          <mesh position={[-1.4, y + 0.16, 0.44]}>
            <boxGeometry args={[0.36, 0.16, 0.03]} />
            <meshStandardMaterial color="#d4af37" metalness={0.75} roughness={0.25} />
          </mesh>
        </group>
      ))}
      {/* Top Classical Cornice */}
      <mesh position={[0, 2.35, 0.06]}>
        <boxGeometry args={[3.78, 0.20, 0.50]} />
        <meshStandardMaterial map={grain} color="#a37f60" roughness={0.7} />
      </mesh>
      <mesh position={[0, 2.45, 0.06]}>
        <boxGeometry args={[3.84, 0.06, 0.54]} />
        <meshStandardMaterial color="#d4af37" roughness={0.3} metalness={0.75} />
      </mesh>
      {/* Bottom Plinth */}
      <mesh position={[0, -2.35, 0.06]}>
        <boxGeometry args={[3.75, 0.22, 0.48]} />
        <meshStandardMaterial map={grain} color="#966d4f" roughness={0.75} />
      </mesh>
      <InstancedBooks />
    </group>
  );
}

interface BookInstance {
  x: number;
  y: number;
  z: number;
  width: number;
  height: number;
  depth: number;
  lean: number;
}

function InstancedBooks() {
  const batches = useMemo(() => {
    const booksByColor = BOOK_COLORS.map((): BookInstance[] => []);
    const accents: BookInstance[] = [];
    const shelfY = [1.6, 0.55, -0.5, -1.55];

    for (let shelfIdx = 0; shelfIdx < shelfY.length; shelfIdx += 1) {
      const sy = shelfY[shelfIdx];
      for (let col = 0; col < 7; col += 1) {
        const index = shelfIdx * 7 + col;
        const heightVar = ((col + shelfIdx) % 4) * 0.05;
        const height = 0.64 + heightVar;
        const lean = (col + shelfIdx) % 6 === 0 ? 0.06 : 0;
        const x = -1.35 + col * 0.45;
        const y = sy + 0.05 + height / 2;
        const colorIdx = (index + shelfIdx) % BOOK_COLORS.length;

        // Solid 3D Book body with clean geometry
        booksByColor[colorIdx].push({
          x,
          y,
          z: 0.36,
          width: 0.34,
          height,
          depth: 0.24,
          lean,
        });

        // Gilded Title Foil Band (positioned proud in front of book spine, zero z-fighting)
        if (index % 2 === 0) {
          accents.push({
            x,
            y: y + 0.08,
            z: 0.49,
            width: 0.26,
            height: 0.08,
            depth: 0.02,
            lean,
          });
        }
      }
    }
    return { booksByColor, accents };
  }, []);

  return (
    <>
      {batches.booksByColor.map((books, index) => (
        <BookMeshBatch
          key={`book-color-${index}`}
          books={books}
          color={BOOK_COLORS[index]}
          roughness={0.75}
        />
      ))}
      <BookMeshBatch
        books={batches.accents}
        color="#d4af37"
        roughness={0.25}
        metalness={0.82}
      />
    </>
  );
}

function BookMeshBatch({
  books,
  color,
  roughness,
  metalness = 0,
}: {
  books: BookInstance[];
  color: string;
  roughness: number;
  metalness?: number;
}) {
  const meshRef = useRef<InstancedMesh>(null);
  const transform = useMemo(() => new Object3D(), []);

  useLayoutEffect(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    books.forEach((book, index) => {
      transform.position.set(book.x, book.y, book.z);
      transform.rotation.set(0, 0, book.lean);
      transform.scale.set(book.width, book.height, book.depth);
      transform.updateMatrix();
      mesh.setMatrixAt(index, transform.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [books, transform]);

  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, books.length]}>
      <boxGeometry args={[1, 1, 1]} />
      <meshStandardMaterial color={color} roughness={roughness} metalness={metalness} />
    </instancedMesh>
  );
}



function RoomCrest({
  room,
  accent,
  active,
}: {
  room: PalaceRoom;
  accent: string;
  active: boolean;
}) {
  // The crest is deliberately static. A pulsing, rocking room number pulled the eye
  // away from the room's own content, and an animated element here costs a frame
  // callback per room for decoration. Active rooms are still distinguished, by the
  // emissive glow on the medallion face below.
  return (
    <group position={[0, 6.34, -4.78]}>
      <mesh>
        <circleGeometry args={[0.46, 32]} />
        <meshStandardMaterial color="#69452f" roughness={0.55} metalness={0.16} />
      </mesh>
      <mesh position-z={0.018}>
        <ringGeometry args={[0.35, 0.44, 32]} />
        <meshStandardMaterial color={accent} metalness={0.78} roughness={0.22} />
      </mesh>
      <mesh position-z={0.028}>
        <circleGeometry args={[0.28, 24]} />
        <meshStandardMaterial
          color="#f5e6d0"
          roughness={0.55}
          emissive={active ? accent : "#000000"}
          emissiveIntensity={active ? 0.25 : 0}
        />
      </mesh>
      <Text position={[0, -0.01, 0.045]} fontSize={0.18} color="#69452f" anchorX="center" anchorY="middle">
        {String(room.cluster_id + 1).padStart(2, "0")}
      </Text>
    </group>
  );
}

function RoomEntrance({ room, empty = false }: { room: PalaceRoom; empty?: boolean }) {
  const trimMap = useMemo(() => marbleTrimTexture(6, 1), []);
  const wallMap = useMemo(() => galleryWallTexture(2, 1), []);

  return (
    <group>
      {/* 1. Flanking facade spandrels up to 9.5m ceiling */}
      <mesh position={[-4.95, 4.75, 4.88]}>
        <boxGeometry args={[2.15, 9.5, 0.38]} />
        <meshStandardMaterial color="#f4ead9" roughness={0.9} />
      </mesh>
      <mesh position={[4.95, 4.75, 4.88]}>
        <boxGeometry args={[2.15, 9.5, 0.38]} />
        <meshStandardMaterial color="#f4ead9" roughness={0.9} />
      </mesh>

      {/* 2. Upper Attic Wall filling above the portal up to 9.5m ceiling */}
      <mesh position={[0, 8.45, 4.88]}>
        <boxGeometry args={[7.75, 2.1, 0.38]} />
        <meshStandardMaterial map={wallMap} roughness={0.52} metalness={0.12} />
      </mesh>

      {/* 3. Solid Fluted Stone Door Jambs (Flush from floor y=0 up to y=7.08) */}
      {[-3.56, 3.56].map((px) => (
        <group key={`room-jamb-${px}`}>
          {/* Main vertical stone jamb pillar */}
          <mesh position={[px, 3.54, 4.86]}>
            <boxGeometry args={[0.52, 7.08, 0.44]} />
            <meshStandardMaterial color="#ebdcc9" roughness={0.65} metalness={0.08} />
          </mesh>
          {/* Gilded base plinth */}
          <mesh position={[px, 0.15, 4.87]}>
            <boxGeometry args={[0.60, 0.30, 0.48]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
          {/* Gilded collar trim at top of jamb */}
          <mesh position={[px, 7.05, 4.87]}>
            <boxGeometry args={[0.58, 0.06, 0.46]} />
            <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
          </mesh>
        </group>
      ))}

      {/* 4. Unified Classical Stone Entablature & Gilded Cornice */}
      {/* Main horizontal stone architrave lintel (rests perfectly on top of jambs) */}
      <mesh position={[0, 7.30, 4.88]}>
        <boxGeometry args={[7.75, 0.44, 0.46]} />
        <meshStandardMaterial color="#ebdcc9" roughness={0.65} metalness={0.08} />
      </mesh>
      {/* Lower gilded bed moulding trim */}
      <mesh position={[0, 7.06, 4.89]}>
        <boxGeometry args={[7.75, 0.04, 0.48]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>
      {/* Upper projecting cornice crown */}
      <mesh position={[0, 7.54, 4.90]}>
        <boxGeometry args={[7.95, 0.10, 0.52]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>

      {/* 5. Threshold saddle on floor */}
      <mesh position={[0, 0.08, 4.75]}>
        <boxGeometry args={[7.25, 0.16, 0.6]} />
        <meshStandardMaterial map={trimMap} color="#e4d6c0" roughness={0.5} metalness={0.1} />
      </mesh>

      {/* 6. Sculpted Gilded Title Plaque with Integrated Room Number Crest */}
      <group position={[0, 8.24, 5.08]}>
        {/* Outer Gilded Tablet Frame */}
        <mesh position-y={0}>
          <boxGeometry args={[5.2, 0.88, 0.04]} />
          <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.82} />
        </mesh>
        {/* Dark Obsidian Inset Plate */}
        <mesh position={[0, 0, 0.024]}>
          <boxGeometry args={[4.96, 0.72, 0.015]} />
          <meshStandardMaterial color="#120c08" roughness={0.4} metalness={0.15} />
        </mesh>
        {/* Inner Dark Bevel */}
        <mesh position={[0, 0, 0.034]}>
          <boxGeometry args={[4.84, 0.60, 0.005]} />
          <meshStandardMaterial color="#1c110b" roughness={0.5} />
        </mesh>

        {/* Room Number Crest Badge (Top Center of Tablet) */}
        <mesh position={[0, 0.20, 0.042]}>
          <boxGeometry args={[1.34, 0.22, 0.01]} />
          <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.82} />
        </mesh>
        <mesh position={[0, 0.20, 0.048]}>
          <boxGeometry args={[1.26, 0.16, 0.005]} />
          <meshStandardMaterial color="#0b1322" roughness={0.3} />
        </mesh>
        {!empty && <Text
          position={[0, 0.20, 0.056]}
          fontSize={0.12}
          color="#fdf4db"
          anchorX="center"
          anchorY="middle"
          fontWeight={800}
          letterSpacing={0.08}
        >
          {`ROOM ${String(room.cluster_id + 1).padStart(2, "0")}`}
        </Text>}

        {/* Room Name Typography */}
        <Text
          position={[0, -0.09, 0.052]}
          fontSize={0.27}
          color="#fff8eb"
          anchorX="center"
          anchorY="middle"
          maxWidth={4.6}
          fontWeight={600}
        >
          {room.name}
        </Text>

        {/* Gilded Corner Rosettes (Positioned neatly inside the four corners) */}
        {[
          [-2.32, 0.26],
          [2.32, 0.26],
          [-2.32, -0.26],
          [2.32, -0.26],
        ].map(([cx, cy], ci) => (
          <group key={`corner-rosette-${ci}`} position={[cx, cy, 0.04]}>
            <mesh>
              <sphereGeometry args={[0.045, 12, 12]} />
              <meshStandardMaterial color="#d4af37" roughness={0.2} metalness={0.88} />
            </mesh>
          </group>
        ))}
      </group>
    </group>
  );
}

function RoomImage({
  url,
  videoUrl,
  playVideo,
  room,
  onSelect,
  empty = false,
}: {
  url: string;
  videoUrl?: string | null;
  /** Prototype mode keeps every supplied whiteboard ready before the visitor turns. */
  playVideo: boolean;
  room: PalaceRoom;
  onSelect: (room: PalaceRoom) => void;
  /** A bare board: nothing to load, hover, or open. */
  empty?: boolean;
}) {
  const [texture, setTexture] = useState<Texture | null>(null);
  const [hovered, setHovered] = useState(false);
  const playableVideoUrl = videoUrl?.startsWith("/static/")
    ? videoUrl.replace("/static/", "/generated/")
    : videoUrl;
  // A missing or undecodable video falls back to the room image.
  const [failedVideo, setFailedVideo] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (empty) return;
    let loadedTexture: Texture | null = null;
    let videoElement: HTMLVideoElement | null = null;

    if (playVideo && playableVideoUrl && failedVideo !== playableVideoUrl) {
      videoElement = document.createElement("video");
      videoElement.src = playableVideoUrl;
      videoElement.crossOrigin = "anonymous";
      videoElement.loop = true;
      videoElement.muted = true;
      videoElement.playsInline = true;
      videoElement.onerror = () => {
        if (active) setFailedVideo(playableVideoUrl);
      };
      videoElement.play().catch(() => {});

      const video = videoElement;
      const onReady = () => {
        if (!active) return;
        loadedTexture = new VideoTexture(video);
        loadedTexture.colorSpace = SRGBColorSpace;
        setTexture(loadedTexture);
      };
      if (video.readyState >= 2) {
        window.setTimeout(onReady, 0);
      } else {
        video.onloadeddata = onReady;
      }
      return () => {
        active = false;
        setTexture(null);
        video.pause();
        video.onloadeddata = null;
        video.onerror = null;
        // Pausing alone leaves the element holding a decoded stream and its network
        // buffer. With every room preloaded that pins six decoders for the life of
        // the page; clearing the source and reloading releases them.
        video.removeAttribute("src");
        video.load();
        loadedTexture?.dispose();
      };
    }

    const img = new window.Image();
    // Locally generated mnemonics arrive as inline data URLs, which are same-origin;
    // requesting CORS on those is unnecessary and rejected by some browsers.
    if (!url.startsWith("data:")) {
      img.crossOrigin = "anonymous";
      img.referrerPolicy = "no-referrer";
    }
    img.src = url;
    img.onload = () => {
      if (!active) return;
      loadedTexture = new Texture(img);
      loadedTexture.colorSpace = SRGBColorSpace;
      loadedTexture.needsUpdate = true;
      setTexture(loadedTexture);
    };
    img.onerror = () => {
      if (active) setTexture(null);
    };
    return () => {
      active = false;
      img.onload = null;
      img.onerror = null;
      // Clearing state before disposing avoids handing the material a texture whose
      // GPU resource has already been released.
      setTexture(null);
      loadedTexture?.dispose();
    };
  }, [url, playableVideoUrl, playVideo, empty, failedVideo]);

  return (
    <group
      onPointerOver={(event) => {
        if (empty) return;
        event.stopPropagation();
        setHovered(true);
      }}
      onPointerOut={() => setHovered(false)}
      onClick={(event) => {
        if (empty) return;
        event.stopPropagation();
        onSelect(room);
      }}
    >
      <mesh position={[0, 3.7, -4.72]}>
        <boxGeometry args={[7.2, 4.8, 0.18]} />
        <meshStandardMaterial
          color="#b48960"
          metalness={0.35}
          roughness={0.4}
          emissive={hovered ? "#855430" : "#000000"}
          emissiveIntensity={hovered ? 0.4 : 0}
        />
      </mesh>
      <mesh position={[0, 3.7, -4.65]}>
        <boxGeometry args={[6.9, 4.5, 0.06]} />
        <meshStandardMaterial color="#f5e6d0" roughness={0.8} />
      </mesh>
      <mesh position={[0, 6.2, -4.56]}>
        <boxGeometry args={[2.4, 0.12, 0.28]} />
        <meshStandardMaterial color="#9b6f4a" metalness={0.6} />
      </mesh>
      <mesh position={[0, 6.15, -4.52]}>
        <boxGeometry args={[2.2, 0.08, 0.32]} />
        <meshStandardMaterial color="#c89b72" metalness={0.5} roughness={0.4} />
      </mesh>
      <pointLight color="#ffe8c2" intensity={hovered ? 3.0 : 1.6} distance={6} position={[0, 5.8, -4.2]} />
      {/* The picture lamp was a bare point light: it lit the board but was never
          itself visible, so the fitting above the frame looked decorative. A short
          wash of haze down the face of the artwork makes it the source it is, and
          it brightens on hover along with the lamp. */}
      <LightShaft
        position={[0, 6.05, -4.35]}
        width={5.4}
        height={3.0}
        color="#ffe3ae"
        opacity={hovered ? 0.2 : 0.12}
      />
      <mesh position={[0, 3.7, -4.61]}>
        <planeGeometry args={[6.75, 4.35]} />
        <meshBasicMaterial
          key={texture ? texture.uuid : "no-tex"}
          color={texture ? "white" : "#d8c3ae"}
          map={texture}
          toneMapped={false}
        />
      </mesh>

      {hovered && (
        <Html position={[3.8, 3.8, -4.3]} center distanceFactor={10} className="r3f-room-badge" zIndexRange={[100, 0]}>
          <div
            className="r3f-badge-card"
            onClick={(event) => {
              event.stopPropagation();
              onSelect(room);
            }}
          >
            <header>
              <span>TOPIC ROOM {room.cluster_id + 1}</span>
              <strong>{room.name}</strong>
            </header>
            <p>{room.summary}</p>
            <div className="r3f-badge-tags">
              {room.keywords.slice(0, 4).map((keyword) => (
                <span key={keyword}>#{keyword}</span>
              ))}
            </div>
            <footer>
              <span>Click to inspect full room evidence →</span>
            </footer>
          </div>
        </Html>
      )}
    </group>
  );
}

function MemoryObject({
  index,
  room,
  onSelect,
}: {
  index?: number;
  room?: PalaceRoom;
  onSelect?: (room: PalaceRoom) => void;
}) {
  return null;
}

function SourcePlinth({
  index,
  source,
  room,
  onEvidence,
}: {
  index: number;
  source: PalaceRoomSource;
  room: PalaceRoom;
  onEvidence: (room: PalaceRoom, source: PalaceRoomSource) => void;
}) {
  const side = index % 2 === 0 ? -1 : 1;
  const row = Math.floor(index / 2);
  const [hovered, setHovered] = useState(false);
  const relicRef = useRef<Group>(null);
  const stone = useMemo(() => plinthStoneTexture(), []);

  useFrame(({ clock }, delta) => {
    if (!relicRef.current) return;
    relicRef.current.rotation.y += delta * (hovered ? 1.4 : 0.45);
    relicRef.current.position.y =
      1.58 + row * 0.15 + (hovered ? 0.22 : 0) + Math.sin(clock.elapsedTime * 2 + index) * 0.05;
  });

  return (
    <group
      position={[side * 4.3, 0, -1.4 + row * 2.5]}
      onPointerOver={(event) => {
        event.stopPropagation();
        setHovered(true);
      }}
      onPointerOut={() => setHovered(false)}
      onClick={(event) => {
        event.stopPropagation();
        onEvidence(room, source);
      }}
    >
      {/* Museum Plain Ivory Marble Pedestal with Gilded Trims */}
      {/* 0. Grounding patch. A pale pedestal on a pale marble floor is exactly the
             case where a missing contact shadow is most obvious: without it the two
             cream surfaces run together and the plinth loses its footing. */}
      <ContactShadow position={[0, 0.201, 0]} radius={1.15} opacity={0.4} />
      {/* 1. Base Stepped Plinths */}
      <mesh position-y={0.06}>
        <boxGeometry args={[1.22, 0.12, 1.22]} />
        <meshStandardMaterial color="#ebdcc9" roughness={0.42} metalness={0.06} />
      </mesh>
      <mesh position-y={0.14}>
        <boxGeometry args={[1.12, 0.04, 1.12]} />
        <meshStandardMaterial color="#d4af37" roughness={0.25} metalness={0.78} />
      </mesh>

      {/* 2. Main Pristine Ivory Marble Shaft */}
      <mesh position-y={0.65 + row * 0.075}>
        <boxGeometry args={[0.88, 0.98 + row * 0.15, 0.88]} />
        <meshStandardMaterial color="#f7efe4" roughness={0.38} metalness={0.06} />
      </mesh>

      {/* 3. Upper Marble Cornice & Gilded Display Platter */}
      <mesh position-y={1.18 + row * 0.15}>
        <boxGeometry args={[1.06, 0.08, 1.06]} />
        <meshStandardMaterial color="#ebdcc9" roughness={0.42} metalness={0.06} />
      </mesh>
      <mesh position-y={1.24 + row * 0.15}>
        <boxGeometry args={[1.16, 0.04, 1.16]} />
        <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.82} />
      </mesh>

      {/* 4. Front Gilded Relic Label Plaque */}
      <mesh position={[0, 0.72 + row * 0.075, 0.45]}>
        <boxGeometry args={[0.48, 0.18, 0.02]} />
        <meshStandardMaterial color="#d4af37" roughness={0.22} metalness={0.85} />
      </mesh>

      <group ref={relicRef} position-y={1.58 + row * 0.15}>
        {index % 3 === 0 ? (
          <group>
            <mesh>
              <boxGeometry args={[0.56, 0.14, 0.44]} />
              <meshStandardMaterial
                color="#6a3f2b"
                roughness={0.7}
                emissive={hovered ? "#6a3f2b" : "#000000"}
                emissiveIntensity={hovered ? 0.35 : 0}
              />
            </mesh>
            <mesh position={[0.02, 0, 0]}>
              <boxGeometry args={[0.54, 0.1, 0.45]} />
              <meshStandardMaterial
                color="#d4af37"
                metalness={0.6}
                roughness={0.3}
                emissive={hovered ? "#e3ad73" : "#000000"}
                emissiveIntensity={hovered ? 0.5 : 0}
              />
            </mesh>
            <mesh position={[0, 0.1, 0]}>
              <boxGeometry args={[0.35, 0.04, 0.3]} />
              <meshStandardMaterial color="#8a5d3d" roughness={0.75} />
            </mesh>
          </group>
        ) : index % 3 === 1 ? (
          <group>
            <mesh>
              <sphereGeometry args={[0.32, 24, 16]} />
              <meshStandardMaterial
                color="#f7e5b2"
                roughness={0.2}
                metalness={0.35}
                transparent
                opacity={0.88}
                emissive={hovered ? "#ffca6d" : "#000000"}
                emissiveIntensity={hovered ? 0.45 : 0}
              />
            </mesh>
            <mesh>
              <sphereGeometry args={[0.18, 16, 12]} />
              <meshBasicMaterial color="#ffca6d" />
            </mesh>
            <mesh position-y={-0.25}>
              <cylinderGeometry args={[0.08, 0.12, 0.2, 12]} />
              <meshStandardMaterial color="#c89b72" metalness={0.5} roughness={0.4} />
            </mesh>
          </group>
        ) : (
          <group rotation={[0, 0, Math.PI / 2]}>
            <mesh>
              <cylinderGeometry args={[0.11, 0.11, 0.64, 18]} />
              <meshStandardMaterial
                color="#eddac8"
                roughness={0.75}
                emissive={hovered ? "#d4b896" : "#000000"}
                emissiveIntensity={hovered ? 0.35 : 0}
              />
            </mesh>
            <mesh position={[0, 0.33, 0]}>
              <cylinderGeometry args={[0.13, 0.13, 0.05, 18]} />
              <meshStandardMaterial color="#c4976c" metalness={0.5} roughness={0.4} />
            </mesh>
            <mesh position={[0, -0.33, 0]}>
              <cylinderGeometry args={[0.13, 0.13, 0.05, 18]} />
              <meshStandardMaterial color="#c4976c" metalness={0.5} roughness={0.4} />
            </mesh>
            <mesh position={[0.08, 0, 0]}>
              <cylinderGeometry args={[0.08, 0.08, 0.16, 12]} />
              <meshStandardMaterial color="#a64d36" roughness={0.6} />
            </mesh>
            <mesh position={[0.18, 0, 0]}>
              <sphereGeometry args={[0.06, 8, 8]} />
              <meshStandardMaterial color="#d4af37" metalness={0.6} roughness={0.3} />
            </mesh>
          </group>
        )}
      </group>

      {/* Hover feedback is the emissive halo below, not a light: a zero-intensity
          point light still counts toward the shader's light loop. */}
      <mesh position={[0, 1.8 + row * 0.15, 0]}>
        <sphereGeometry args={[0.35, 12, 12]} />
        <meshBasicMaterial color="#f0aa54" transparent opacity={hovered ? 0.3 : 0} />
      </mesh>

      {hovered && (
        <Html position={[0, 2.35 + row * 0.15, 0]} center distanceFactor={9} className="r3f-source-tooltip" zIndexRange={[100, 0]}>
          <div
            className="r3f-source-card"
            onClick={(event) => {
              event.stopPropagation();
              onEvidence(room, source);
            }}
          >
            <header>
              <strong>Source {index + 1} · {source.filename}</strong>
              <span>Page {source.page_num}</span>
            </header>
            <p>&ldquo;{source.preview.slice(0, 115)}&hellip;&rdquo;</p>
            <footer>
              <span>{source.chunk_count} {source.chunk_count === 1 ? "chunk" : "chunks"} · Click to view citation</span>
            </footer>
          </div>
        </Html>
      )}
    </group>
  );
}
