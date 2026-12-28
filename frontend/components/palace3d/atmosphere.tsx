"use client";

/**
 * Atmosphere layer for the palace.
 *
 * Everything here is about the light in the room rather than the stone in it, and
 * all of it is deliberately cheap: the palace renders with no shadow maps and no
 * post-processing pass, under a 30fps cap with an adaptive pixel ratio beneath it.
 * So the depth comes from painted contact patches, additive shafts and a reflection
 * probe instead of from a renderer feature that would cost a second scene traversal
 * every frame.
 */

import { useFrame, useThree } from "@react-three/fiber";
import { memo, useEffect, useMemo, useRef } from "react";
import {
  AdditiveBlending,
  DoubleSide,
  Euler,
  Group,
  PMREMGenerator,
  PointLight,
  Quaternion,
  Vector3,
  type Texture,
} from "three";
import {
  glowSpriteTexture,
  lightShaftTexture,
  palaceEnvironmentTexture,
  softShadowTexture,
} from "./surfaces";

/**
 * Installs a PMREM reflection probe built from the palace's own painted panorama.
 *
 * This is the single largest visual change in the atmosphere layer, and it fixes a
 * real defect rather than adding an effect: a `meshStandardMaterial` at metalness
 * 0.78 has no diffuse response at all, so with `scene.environment` unset every
 * gilded collar, handrail, rosette and plaque in the palace was shading to
 * near-black. With a probe they read as gold.
 *
 * The probe is generated once from a 512x256 canvas, so the cost is one PMREM pass
 * at mount and nothing per frame. Intensity is held well under 1 because the hall
 * is candle-lit: the probe is meant to give metal something to catch, not to
 * become a second key light.
 */
function PalaceEnvironmentProbe() {
  // Reached through the store's own getter rather than by selecting `gl` and
  // `scene` directly: the probe has to be installed ONTO the renderer and the
  // scene, and the compiler's immutability rule -- correctly -- refuses a write to
  // anything a hook handed back.
  const get = useThree((state) => state.get);

  useEffect(() => {
    const { gl, scene } = get();
    const previousEnvironment = scene.environment;
    const previousIntensity = scene.environmentIntensity;
    let pmrem: PMREMGenerator | null = null;
    let target: ReturnType<PMREMGenerator["fromEquirectangular"]> | null = null;

    const dispose = () => {
      target?.dispose();
      pmrem?.dispose();
    };
    // A restored context comes back with empty render targets, so the probe has
    // to be rebuilt or every gilded surface stays near-black.
    const build = () => {
      dispose();
      pmrem = new PMREMGenerator(gl);
      target = pmrem.fromEquirectangular(palaceEnvironmentTexture());
      scene.environment = target.texture;
    };

    build();
    scene.environmentIntensity = 0.42;
    // ACES is already R3F's default tone map; the small lift keeps the marble from
    // sitting flat once the probe adds its specular term back on top.
    gl.toneMappingExposure = 1.06;
    gl.domElement.addEventListener("webglcontextrestored", build);

    return () => {
      gl.domElement.removeEventListener("webglcontextrestored", build);
      scene.environment = previousEnvironment;
      scene.environmentIntensity = previousIntensity;
      dispose();
    };
  }, [get]);

  return null;
}

export const PalaceEnvironment = memo(PalaceEnvironmentProbe);

/**
 * A painted contact patch, standing in for the ambient occlusion a shadow-free
 * scene cannot produce.
 *
 * Sits a hair above whatever floor it is laid on with `depthWrite` off, so it never
 * fights the marble for the depth buffer or occludes the carpet drawn beside it.
 */
export const ContactShadow = memo(function ContactShadow({
  position,
  radius,
  stretch = 1,
  opacity = 0.34,
  rotationY = 0,
}: {
  position: [number, number, number];
  /** Half-width of the patch, in world units. */
  radius: number;
  /** Multiplier on the depth axis, for long objects like casework and stairs. */
  stretch?: number;
  opacity?: number;
  rotationY?: number;
}) {
  const alphaMap = useMemo<Texture>(() => softShadowTexture(), []);

  return (
    <mesh
      position={position}
      rotation={[-Math.PI / 2, 0, rotationY]}
      scale={[radius, radius * stretch, 1]}
      renderOrder={1}
    >
      <planeGeometry args={[2, 2]} />
      <meshBasicMaterial
        color="#150c06"
        alphaMap={alphaMap}
        transparent
        opacity={opacity}
        depthWrite={false}
        toneMapped={false}
      />
    </mesh>
  );
});

/**
 * A visible beam of light hanging in the air, on a quad that keeps its face turned
 * to the visitor.
 *
 * The beam's spread and falloff are painted into the map, so the quad has no
 * silhouette of its own and nothing about it reads as flat geometry however the
 * visitor circles it. Only the yaw tracks the camera: a light shaft is anchored to
 * the vertical, and letting it pitch as well would have it visibly tip over when
 * the visitor looks up at the ceiling.
 *
 * `position` is the SOURCE of the beam -- the lamp or the opening it falls from --
 * and the quad is hung below that point.
 *
 * The parent's own yaw is subtracted out, because these are placed inside rotated
 * groups (each sconce, and each topic room sits on its own rotation) and a beam
 * that inherited that rotation would face the wrong way in exactly the rooms
 * furthest from the entrance.
 */
export const LightShaft = memo(function LightShaft({
  position,
  width,
  height,
  color = "#ffd9a0",
  opacity = 0.11,
}: {
  /** World-space source point; the beam hangs downward from here. */
  position: [number, number, number];
  /** Width at the widest (lowest) point of the beam. */
  width: number;
  height: number;
  color?: string;
  opacity?: number;
}) {
  const map = useMemo<Texture>(() => lightShaftTexture(), []);
  const group = useRef<Group>(null);
  const worldPosition = useMemo(() => new Vector3(), []);
  const parentQuaternion = useMemo(() => new Quaternion(), []);
  const parentEuler = useMemo(() => new Euler(0, 0, 0, "YXZ"), []);

  useFrame(({ camera }) => {
    const node = group.current;
    if (!node) return;
    node.getWorldPosition(worldPosition);
    const facing = Math.atan2(
      camera.position.x - worldPosition.x,
      camera.position.z - worldPosition.z,
    );
    let parentYaw = 0;
    if (node.parent) {
      node.parent.getWorldQuaternion(parentQuaternion);
      parentYaw = parentEuler.setFromQuaternion(parentQuaternion, "YXZ").y;
    }
    node.rotation.y = facing - parentYaw;
  });

  return (
    <group ref={group} position={position}>
      <mesh position={[0, -height / 2, 0]} renderOrder={4}>
        <planeGeometry args={[width, height]} />
        <meshBasicMaterial
          map={map}
          color={color}
          transparent
          opacity={opacity}
          blending={AdditiveBlending}
          depthWrite={false}
          side={DoubleSide}
          toneMapped={false}
        />
      </mesh>
    </group>
  );
});

/**
 * The warm pool a light throws onto the floor it hangs above.
 *
 * Additive rather than a second lamp: a `pointLight` close enough to the marble to
 * read as a pool would blow out everything else standing in it, and the palace is
 * already carrying a dozen of them.
 */
export const GlowPool = memo(function GlowPool({
  position,
  radius,
  color = "#ffce87",
  opacity = 0.2,
  vertical = false,
  rotationY = 0,
}: {
  position: [number, number, number];
  radius: number;
  color?: string;
  opacity?: number;
  /** Lay the pool against a wall instead of on the floor. */
  vertical?: boolean;
  rotationY?: number;
}) {
  const map = useMemo<Texture>(() => glowSpriteTexture(), []);

  return (
    <mesh
      position={position}
      rotation={vertical ? [0, rotationY, 0] : [-Math.PI / 2, 0, rotationY]}
      renderOrder={3}
    >
      <planeGeometry args={[radius * 2, radius * 2]} />
      <meshBasicMaterial
        map={map}
        color={color}
        transparent
        opacity={opacity}
        blending={AdditiveBlending}
        depthWrite={false}
        toneMapped={false}
      />
    </mesh>
  );
});

/**
 * Drives a light with layered, incommensurate sines so a candle flame never settles
 * into a visible loop.
 *
 * Two frequencies with an irrational-ish ratio beat against each other for long
 * enough that the eye reads it as flicker rather than as a pulse, and it costs one
 * float assignment per light per frame. The `seed` decorrelates neighbouring lamps
 * so a row of sconces does not breathe in unison.
 */
export const FlickerLight = memo(function FlickerLight({
  position,
  color = "#ffd899",
  intensity,
  distance,
  decay = 2,
  seed = 0,
  amount = 0.16,
}: {
  position: [number, number, number];
  color?: string;
  intensity: number;
  distance: number;
  decay?: number;
  seed?: number;
  /** Peak deviation as a fraction of the base intensity. */
  amount?: number;
}) {
  const light = useRef<PointLight>(null);

  useFrame(({ clock }) => {
    const target = light.current;
    if (!target) return;
    const t = clock.getElapsedTime();
    const wobble =
      Math.sin(t * 5.3 + seed) * 0.6 + Math.sin(t * 11.9 + seed * 2.1) * 0.4;
    target.intensity = intensity * (1 + wobble * amount);
  });

  return (
    <pointLight
      ref={light}
      position={position}
      color={color}
      intensity={intensity}
      distance={distance}
      decay={decay}
    />
  );
});
