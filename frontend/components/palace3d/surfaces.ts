/**
 * Procedural surface textures for the palace floor and ceiling.
 *
 * These replace fields of small box meshes. A painted texture carries detail that
 * flat boxes cannot - marble veining, grout shadow, coffer depth shading, gilded
 * rosettes - while costing a single draw call for the whole surface instead of one
 * per tile or per panel. Everything is drawn once into an offscreen canvas at module
 * scope and reused for the life of the page, so there is no per-frame work at all.
 *
 * Generation is seeded, so the same stone pattern appears on every load and the
 * palace does not look subtly different each time it is opened.
 */

import {
  CanvasTexture,
  ClampToEdgeWrapping,
  EquirectangularReflectionMapping,
  NoColorSpace,
  RepeatWrapping,
  SRGBColorSpace,
  type Texture,
} from "three";

/** Small deterministic PRNG (mulberry32) so surfaces are stable across reloads. */
function seeded(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function canvas(width: number, height = width): { ctx: CanvasRenderingContext2D; el: HTMLCanvasElement } {
  const el = document.createElement("canvas");
  el.width = width;
  el.height = height;
  const ctx = el.getContext("2d");
  if (!ctx) throw new Error("2D canvas context unavailable for palace surfaces");
  return { ctx, el };
}

function finish(el: HTMLCanvasElement, repeatX: number, repeatY: number): Texture {
  const texture = new CanvasTexture(el);
  texture.colorSpace = SRGBColorSpace;
  texture.wrapS = RepeatWrapping;
  texture.wrapT = RepeatWrapping;
  texture.repeat.set(repeatX, repeatY);
  // The hall floor is viewed almost edge-on down its whole length, which is the
  // worst case for mipmap blur. 16 is the ceiling on effectively every desktop GPU
  // and it is what keeps the marble seams and carpet weave legible into the
  // distance instead of dissolving into grey a few metres out.
  texture.anisotropy = 16;
  texture.needsUpdate = true;
  return texture;
}

let marbleColor: Texture | null = null;
let marbleRough: Texture | null = null;
let cofferColor: Texture | null = null;
let enchantedSkyColor: Texture | null = null;
let carpetColor: Texture | null = null;
const variants = new Map<string, Texture>();
let roomWall: Texture | null = null;
let roomFloor: Texture | null = null;
let columnShaft: Texture | null = null;
let columnCapital: Texture | null = null;
let wood: Texture | null = null;
let plinthStone: Texture | null = null;

/**
 * The painted surfaces are cached once, so each tiling gets its own clone:
 * callers ask for different repeats of the same canvas. Clones share the image.
 */
function tiled(base: Texture, repeatX: number, repeatY: number): Texture {
  const key = `${base.uuid}:${repeatX}x${repeatY}`;
  const cached = variants.get(key);
  if (cached) return cached;
  const clone = base.clone();
  clone.repeat.set(repeatX, repeatY);
  clone.needsUpdate = true;
  variants.set(key, clone);
  return clone;
}

/**
 * Polished cream marble in a four-tile block, with veining, grout, and wear.
 *
 * One tile of the canvas covers one 2x2 group of floor slabs, so the seams line up
 * when the texture repeats across the hall.
 */
export function marbleFloorTextures(repeatX = 12, repeatY = 24): {
  map: Texture;
  roughnessMap: Texture;
} {
  if (!marbleColor || !marbleRough) {
    const size = 512;
    const { ctx, el } = canvas(size);
    const random = seeded(0x5eed1);

    ctx.fillStyle = "#efe0cd";
    ctx.fillRect(0, 0, size, size);

    // Broad tonal drift so the stone is not a flat colour field.
    for (let i = 0; i < 26; i += 1) {
      const cx = random() * size;
      const cy = random() * size;
      const radius = 60 + random() * 150;
      const blob = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
      const warm = random() > 0.5;
      blob.addColorStop(0, warm ? "rgba(226,203,178,0.40)" : "rgba(250,242,232,0.42)");
      blob.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = blob;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();
    }

    // Veining: a few strong seams with finer branches hanging off them.
    const vein = (width: number, alpha: number, tint: string) => {
      ctx.strokeStyle = tint;
      ctx.globalAlpha = alpha;
      ctx.lineWidth = width;
      ctx.lineCap = "round";
      ctx.beginPath();
      let x = random() * size;
      let y = -20;
      ctx.moveTo(x, y);
      while (y < size + 20) {
        const nextX = x + (random() - 0.5) * 120;
        const nextY = y + 40 + random() * 60;
        ctx.quadraticCurveTo(x + (random() - 0.5) * 70, (y + nextY) / 2, nextX, nextY);
        x = nextX;
        y = nextY;
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    };
    for (let i = 0; i < 5; i += 1) vein(1.6 + random() * 1.6, 0.30, "#a98a6d");
    for (let i = 0; i < 14; i += 1) vein(0.5 + random() * 0.7, 0.18, "#b89b7e");

    // Fine speckle keeps the surface from reading as plastic at close range.
    for (let i = 0; i < 2600; i += 1) {
      ctx.fillStyle = random() > 0.5 ? "rgba(255,250,243,0.5)" : "rgba(150,124,100,0.20)";
      ctx.fillRect(random() * size, random() * size, 1, 1);
    }

    // Grout: the canvas holds a 2x2 slab layout, so seams fall on the midlines.
    const half = size / 2;
    ctx.strokeStyle = "rgba(120,96,74,0.55)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(half, 0); ctx.lineTo(half, size);
    ctx.moveTo(0, half); ctx.lineTo(size, half);
    ctx.moveTo(0, 0); ctx.lineTo(size, 0);
    ctx.moveTo(0, 0); ctx.lineTo(0, size);
    ctx.stroke();
    // A lighter line just inside each seam reads as the chamfered slab edge.
    ctx.strokeStyle = "rgba(255,248,238,0.5)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(half + 2.5, 0); ctx.lineTo(half + 2.5, size);
    ctx.moveTo(0, half + 2.5); ctx.lineTo(size, half + 2.5);
    ctx.stroke();

    marbleColor = finish(el, repeatX, repeatY);

    // Roughness map: polished slab centres, duller grout and worn patches.
    const rough = canvas(size);
    rough.ctx.fillStyle = "#3a3a3a";
    rough.ctx.fillRect(0, 0, size, size);
    const wear = seeded(0xb00c);
    for (let i = 0; i < 40; i += 1) {
      const cx = wear() * size;
      const cy = wear() * size;
      const radius = 40 + wear() * 120;
      const g = rough.ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
      g.addColorStop(0, "rgba(150,150,150,0.35)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      rough.ctx.fillStyle = g;
      rough.ctx.beginPath();
      rough.ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      rough.ctx.fill();
    }
    rough.ctx.strokeStyle = "rgba(210,210,210,0.9)";
    rough.ctx.lineWidth = 4;
    rough.ctx.beginPath();
    rough.ctx.moveTo(half, 0); rough.ctx.lineTo(half, size);
    rough.ctx.moveTo(0, half); rough.ctx.lineTo(size, half);
    rough.ctx.stroke();

    marbleRough = new CanvasTexture(rough.el);
    marbleRough.wrapS = RepeatWrapping;
    marbleRough.wrapT = RepeatWrapping;
    marbleRough.repeat.set(repeatX, repeatY);
    marbleRough.anisotropy = 8;
    marbleRough.needsUpdate = true;
  }
  return { map: tiled(marbleColor, repeatX, repeatY), roughnessMap: tiled(marbleRough, repeatX, repeatY) };
}

/**
 * A painted coffered ceiling panel: recessed box with shaded bevels and a gilded rosette.
 */
export function cofferedCeilingTexture(repeatX = 5, repeatY = 10): Texture {
  if (!cofferColor) {
    const size = 1024;
    const { ctx, el } = canvas(size);

    ctx.fillStyle = "#e5d4bd";
    ctx.fillRect(0, 0, size, size);

    const inset = 92;
    const inner = size - inset * 2;

    const tiers = [
      { pad: 34, top: "#9a7a5b", bottom: "#fdf5e8" },
      { pad: 18, top: "#ad8d6d", bottom: "#f7ecdb" },
      { pad: 4, top: "#c0a382", bottom: "#f2e6d2" },
    ];
    for (const tier of tiers) {
      const g = ctx.createLinearGradient(0, inset - tier.pad, 0, size - inset + tier.pad);
      g.addColorStop(0, tier.top);
      g.addColorStop(0.55, "#e0cbae");
      g.addColorStop(1, tier.bottom);
      ctx.fillStyle = g;
      ctx.fillRect(
        inset - tier.pad, inset - tier.pad,
        inner + tier.pad * 2, inner + tier.pad * 2,
      );
    }

    const sky = ctx.createRadialGradient(size / 2, size / 2, 20, size / 2, size / 2, inner * 0.72);
    sky.addColorStop(0, "#f7f2e6");
    sky.addColorStop(0.55, "#eae6dc");
    sky.addColorStop(1, "#ded3c0");
    ctx.fillStyle = sky;
    ctx.fillRect(inset, inset, inner, inner);

    const shade = ctx.createLinearGradient(inset, inset, inset, inset + 150);
    shade.addColorStop(0, "rgba(84,54,32,0.34)");
    shade.addColorStop(1, "rgba(84,54,32,0)");
    ctx.fillStyle = shade;
    ctx.fillRect(inset, inset, inner, 150);

    ctx.strokeStyle = "#d9b458";
    ctx.lineWidth = 7;
    ctx.strokeRect(inset + 44, inset + 44, inner - 88, inner - 88);
    ctx.strokeStyle = "rgba(122,94,38,0.5)";
    ctx.lineWidth = 2;
    ctx.strokeRect(inset + 52, inset + 52, inner - 104, inner - 104);

    const cx = size / 2;
    const cy = size / 2;

    ctx.strokeStyle = "rgba(198,160,78,0.75)";
    ctx.lineWidth = 3;
    for (let i = 0; i < 32; i += 1) {
      const a = (i / 32) * Math.PI * 2;
      ctx.beginPath();
      ctx.arc(cx + Math.cos(a) * 150, cy + Math.sin(a) * 150, 26, 0, Math.PI * 2);
      ctx.stroke();
    }

    const petalRings = [
      { r: 120, n: 16, fill: "#d7c49c" },
      { r: 88, n: 12, fill: "#e4d4ae" },
      { r: 58, n: 8, fill: "#efe1bf" },
    ];
    for (const ring of petalRings) {
      for (let i = 0; i < ring.n; i += 1) {
        const a = (i / ring.n) * Math.PI * 2;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(a);
        ctx.fillStyle = ring.fill;
        ctx.beginPath();
        ctx.ellipse(ring.r * 0.62, 0, ring.r * 0.4, ring.r * 0.15, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "rgba(122,94,52,0.35)";
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.restore();
      }
    }
    const boss = ctx.createRadialGradient(cx - 8, cy - 12, 4, cx, cy, 46);
    boss.addColorStop(0, "#fbeec0");
    boss.addColorStop(0.5, "#d9b458");
    boss.addColorStop(1, "#a3802f");
    ctx.fillStyle = boss;
    ctx.beginPath();
    ctx.arc(cx, cy, 44, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(110,84,32,0.55)";
    ctx.lineWidth = 2;
    ctx.stroke();

    cofferColor = finish(el, repeatX, repeatY);
  }
  return tiled(cofferColor, repeatX, repeatY);
}

/**
 * Procedural enchanted night sky ceiling texture (Hogwarts Great Hall enchanted ceiling).
 */
export function enchantedCeilingTexture(repeatX = 2, repeatY = 6): Texture {
  if (!enchantedSkyColor) {
    const size = 1024;
    const { ctx, el } = canvas(size);
    const rng = seeded(1997);

    const baseGrad = ctx.createLinearGradient(0, 0, size, size);
    baseGrad.addColorStop(0, "#040714");
    baseGrad.addColorStop(0.35, "#091026");
    baseGrad.addColorStop(0.7, "#0c0d29");
    baseGrad.addColorStop(1, "#030510");
    ctx.fillStyle = baseGrad;
    ctx.fillRect(0, 0, size, size);

    const nebulae = [
      { x: size * 0.25, y: size * 0.3, r: size * 0.45, color: "rgba(58, 35, 110, 0.35)" },
      { x: size * 0.75, y: size * 0.65, r: size * 0.5, color: "rgba(22, 58, 120, 0.38)" },
      { x: size * 0.5, y: size * 0.5, r: size * 0.4, color: "rgba(80, 40, 105, 0.25)" },
      { x: size * 0.8, y: size * 0.2, r: size * 0.35, color: "rgba(35, 80, 130, 0.3)" },
      { x: size * 0.15, y: size * 0.85, r: size * 0.38, color: "rgba(70, 30, 95, 0.28)" },
    ];
    for (const neb of nebulae) {
      const g = ctx.createRadialGradient(neb.x, neb.y, 10, neb.x, neb.y, neb.r);
      g.addColorStop(0, neb.color);
      g.addColorStop(0.6, neb.color.replace(/[\d\.]+\)$/, "0.1)"));
      g.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(neb.x, neb.y, neb.r, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.strokeStyle = "rgba(175, 205, 255, 0.16)";
    ctx.lineWidth = 1;
    for (let c = 0; c < 6; c++) {
      const cx = rng() * size * 0.8 + size * 0.1;
      const cy = rng() * size * 0.8 + size * 0.1;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      let px = cx;
      let py = cy;
      for (let s = 0; s < 4; s++) {
        px += (rng() - 0.5) * 110;
        py += (rng() - 0.5) * 110;
        ctx.lineTo(px, py);
      }
      ctx.stroke();
    }

    for (let i = 0; i < 650; i++) {
      const x = rng() * size;
      const y = rng() * size;
      const radius = rng() * 1.3 + 0.5;
      const alpha = rng() * 0.7 + 0.3;
      const hue = rng() > 0.7 ? "200, 225, 255" : rng() > 0.4 ? "255, 245, 220" : "255, 255, 255";
      ctx.fillStyle = `rgba(${hue}, ${alpha})`;
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fill();
    }

    for (let i = 0; i < 48; i++) {
      const x = rng() * size;
      const y = rng() * size;
      const r = rng() * 2.2 + 1.8;
      const spikeLen = r * 5.5;

      const halo = ctx.createRadialGradient(x, y, 0.5, x, y, r * 4.5);
      halo.addColorStop(0, "rgba(220, 240, 255, 0.95)");
      halo.addColorStop(0.3, "rgba(160, 200, 255, 0.45)");
      halo.addColorStop(1, "rgba(100, 150, 255, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(x, y, r * 4.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x, y, r * 0.9, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = "rgba(235, 245, 255, 0.65)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(x - spikeLen, y);
      ctx.lineTo(x + spikeLen, y);
      ctx.moveTo(x, y - spikeLen);
      ctx.lineTo(x, y + spikeLen);
      ctx.stroke();
    }

    enchantedSkyColor = finish(el, repeatX, repeatY);
  }
  return tiled(enchantedSkyColor, repeatX, repeatY);
}

/**
 * A marble variant scaled for small trim surfaces such as stair treads.
 */
export function marbleTrimTexture(repeatX = 3, repeatY = 1): Texture {
  return tiled(marbleFloorTextures().map, repeatX, repeatY);
}

/**
 * Panelled room wall: plaster above a dado rail, raised wainscot panels below.
 */
export function roomWallTexture(repeatX = 3): Texture {
  if (!roomWall) {
    const width = 1024;
    const height = 1024;
    const el = document.createElement("canvas");
    el.width = width;
    el.height = height;
    const ctx = el.getContext("2d");
    if (!ctx) throw new Error("2D canvas context unavailable for palace surfaces");

    ctx.fillStyle = "#f3ece1";
    ctx.fillRect(0, 0, width, height);

    const dadoY = height * 0.62;

    ctx.fillStyle = "#f0e8db";
    ctx.fillRect(0, dadoY, width, height - dadoY);

    const panels = 2;
    const gap = 52;
    const panelWidth = (width - gap * (panels + 1)) / panels;
    const panelTop = dadoY + 68;
    const panelHeight = height - panelTop - 80;
    for (let i = 0; i < panels; i += 1) {
      const x = gap + i * (panelWidth + gap);
      ctx.fillStyle = "#e6dbc9";
      ctx.fillRect(x - 8, panelTop - 8, panelWidth + 16, panelHeight + 16);
      ctx.fillStyle = "#fffaf1";
      ctx.fillRect(x - 8, panelTop - 8, panelWidth + 16, 6);
      ctx.fillStyle = "#d8ccb6";
      ctx.fillRect(x - 8, panelTop + panelHeight + 2, panelWidth + 16, 6);
      ctx.fillStyle = "#f6efe4";
      ctx.fillRect(x, panelTop, panelWidth, panelHeight);
      ctx.strokeStyle = "rgba(203,188,164,0.5)";
      ctx.lineWidth = 3;
      ctx.strokeRect(x + 22, panelTop + 22, panelWidth - 44, panelHeight - 44);
    }

    ctx.fillStyle = "#e7dbc4";
    ctx.fillRect(0, dadoY - 20, width, 26);
    ctx.fillStyle = "#d5c6a9";
    ctx.fillRect(0, dadoY + 6, width, 6);
    ctx.fillStyle = "#e9ddc7";
    ctx.fillRect(0, height - 52, width, 52);
    ctx.fillStyle = "#d0bc9d";
    ctx.fillRect(0, height - 58, width, 7);
    ctx.fillStyle = "#ece0ca";
    ctx.fillRect(0, height * 0.11, width, 12);

    roomWall = new CanvasTexture(el);
    roomWall.colorSpace = SRGBColorSpace;
    roomWall.wrapS = RepeatWrapping;
    roomWall.wrapT = ClampToEdgeWrapping;
    roomWall.repeat.set(repeatX, 1);
    roomWall.anisotropy = 8;
    roomWall.needsUpdate = true;
  }
  return tiled(roomWall, repeatX, 1);
}

let galleryWall: Texture | null = null;

export function galleryWallTexture(repeatX = 2, repeatY = 1): Texture {
  if (!galleryWall) {
    const width = 1024;
    const height = 1024;
    const { ctx, el } = canvas(width, height);

    ctx.fillStyle = "#efe3d6";
    ctx.fillRect(0, 0, width, height);

    ctx.strokeStyle = "rgba(185, 160, 138, 0.25)";
    ctx.lineWidth = 2;
    for (let y = 128; y < height; y += 128) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
      ctx.stroke();
    }

    ctx.fillStyle = "rgba(195, 170, 148, 0.2)";
    ctx.fillRect(0, height * 0.7, width, height * 0.3);

    galleryWall = finish(el, repeatX, repeatY);
  }
  return tiled(galleryWall, repeatX, repeatY);
}

/**
 * Room floor: a polished marble field inside a brass inlay border.
 */
export function roomFloorTexture(): Texture {
  if (!roomFloor) {
    const size = 512;
    const { ctx, el } = canvas(size);
    const random = seeded(0x3f10);

    ctx.fillStyle = "#e9dac6";
    ctx.fillRect(0, 0, size, size);
    for (let i = 0; i < 22; i += 1) {
      const cx = random() * size;
      const cy = random() * size;
      const r = 50 + random() * 120;
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
      g.addColorStop(0, random() > 0.5 ? "rgba(255,250,240,0.4)" : "rgba(205,180,153,0.32)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.strokeStyle = "rgba(168,140,112,0.30)";
    ctx.lineWidth = 1.4;
    for (let i = 0; i < 12; i += 1) {
      ctx.beginPath();
      let x = random() * size;
      let y = -10;
      ctx.moveTo(x, y);
      while (y < size + 10) {
        const nx = x + (random() - 0.5) * 110;
        const ny = y + 50 + random() * 60;
        ctx.quadraticCurveTo(x, (y + ny) / 2, nx, ny);
        x = nx; y = ny;
      }
      ctx.stroke();
    }

    ctx.strokeStyle = "#d4af37";
    ctx.lineWidth = 10;
    ctx.strokeRect(26, 26, size - 52, size - 52);
    ctx.strokeStyle = "rgba(120,94,40,0.5)";
    ctx.lineWidth = 2;
    ctx.strokeRect(21, 21, size - 42, size - 42);
    ctx.strokeStyle = "#c9a227";
    ctx.lineWidth = 3;
    ctx.strokeRect(52, 52, size - 104, size - 104);

    ctx.strokeStyle = "rgba(140,116,92,0.35)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(size / 2, 52); ctx.lineTo(size / 2, size - 52);
    ctx.moveTo(52, size / 2); ctx.lineTo(size - 52, size / 2);
    ctx.stroke();

    roomFloor = finish(el, 1, 1);
    roomFloor.wrapS = ClampToEdgeWrapping;
    roomFloor.wrapT = ClampToEdgeWrapping;
    roomFloor.needsUpdate = true;
  }
  return roomFloor;
}

/**
 * Polished royal ivory marble column shaft with elegant fluting, gilded pinstripes, and subtle veining.
 */
export function columnShaftTexture(): Texture {
  if (!columnShaft) {
    const width = 1024;
    const height = 512;
    const { ctx, el } = canvas(width, height);
    const random = seeded(0x0c01);

    ctx.fillStyle = "#faf5ec";
    ctx.fillRect(0, 0, width, height);

    for (let i = 0; i < 24; i++) {
      const cx = random() * width;
      const cy = random() * height;
      const rad = 60 + random() * 140;
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rad);
      g.addColorStop(0, "rgba(232, 218, 198, 0.38)");
      g.addColorStop(1, "rgba(250, 245, 236, 0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, rad, 0, Math.PI * 2);
      ctx.fill();
    }

    const flutes = 24;
    const fluteWidth = width / flutes;
    for (let i = 0; i < flutes; i += 1) {
      const x = i * fluteWidth;
      const g = ctx.createLinearGradient(x, 0, x + fluteWidth, 0);
      g.addColorStop(0.0, "#bca388");
      g.addColorStop(0.18, "#ddcbba");
      g.addColorStop(0.5, "#fffdf9");
      g.addColorStop(0.82, "#ddcbba");
      g.addColorStop(1.0, "#bca388");
      ctx.fillStyle = g;
      ctx.fillRect(x, 0, fluteWidth, height);

      ctx.fillStyle = "rgba(212, 175, 55, 0.5)";
      ctx.fillRect(x + fluteWidth - 1.2, 0, 1.4, height);
      ctx.fillStyle = "rgba(255, 255, 255, 0.7)";
      ctx.fillRect(x + fluteWidth * 0.48, 0, 1.2, height);
    }

    for (let i = 0; i < 400; i += 1) {
      ctx.fillStyle = random() > 0.5 ? "rgba(255, 255, 255, 0.35)" : "rgba(180, 150, 120, 0.15)";
      ctx.fillRect(random() * width, random() * height, 1, 8 + random() * 25);
    }

    columnShaft = new CanvasTexture(el);
    columnShaft.colorSpace = SRGBColorSpace;
    columnShaft.wrapS = RepeatWrapping;
    columnShaft.wrapT = ClampToEdgeWrapping;
    columnShaft.anisotropy = 8;
    columnShaft.needsUpdate = true;
  }
  return columnShaft;
}

/** Corinthian / Composite capital: sculpted acanthus leaves, gilded relief, and egg-and-dart astragal. */
export function columnCapitalTexture(): Texture {
  if (!columnCapital) {
    const width = 1024;
    const height = 512;
    const { ctx, el } = canvas(width, height);

    ctx.fillStyle = "#eddcca";
    ctx.fillRect(0, 0, width, height);

    const leaf = (cx: number, baseY: number, h: number, w: number, fill: string, gold: boolean) => {
      ctx.fillStyle = fill;
      ctx.beginPath();
      ctx.moveTo(cx, baseY - h);
      ctx.bezierCurveTo(cx + w * 0.8, baseY - h * 0.65, cx + w * 0.55, baseY - h * 0.1, cx, baseY);
      ctx.bezierCurveTo(cx - w * 0.55, baseY - h * 0.1, cx - w * 0.8, baseY - h * 0.65, cx, baseY - h);
      ctx.fill();

      ctx.strokeStyle = "rgba(100, 75, 50, 0.55)";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(cx, baseY - h * 0.95);
      ctx.lineTo(cx, baseY - h * 0.05);
      ctx.stroke();

      if (gold) {
        ctx.strokeStyle = "rgba(220, 185, 75, 0.85)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(cx, baseY - h * 0.7, w * 0.35, 0, Math.PI * 2);
        ctx.stroke();
      }

      ctx.fillStyle = "rgba(255, 250, 240, 0.45)";
      ctx.beginPath();
      ctx.ellipse(cx, baseY - h * 0.72, w * 0.25, h * 0.18, 0, 0, Math.PI * 2);
      ctx.fill();
    };

    const perRow = 8;
    const step = width / perRow;
    for (let i = 0; i < perRow; i += 1) {
      leaf(i * step + step / 2, height, height * 0.65, step * 0.48, "#d8bda0", true);
    }
    for (let i = 0; i < perRow; i += 1) {
      leaf(i * step, height * 0.55, height * 0.52, step * 0.44, "#ecd8be", true);
    }

    ctx.fillStyle = "#d4af37";
    ctx.fillRect(0, height - 18, width, 14);
    ctx.fillStyle = "#fbf1c7";
    for (let i = 0; i < width; i += 24) {
      ctx.beginPath();
      ctx.arc(i + 12, height - 11, 5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = "rgba(90, 68, 30, 0.55)";
    ctx.fillRect(0, height - 4, width, 4);

    columnCapital = new CanvasTexture(el);
    columnCapital.colorSpace = SRGBColorSpace;
    columnCapital.wrapS = RepeatWrapping;
    columnCapital.wrapT = ClampToEdgeWrapping;
    columnCapital.anisotropy = 8;
    columnCapital.needsUpdate = true;
  }
  return columnCapital;
}

/**
 * Figured walnut for casework: bookshelves, benches, frames.
 */
export function woodTexture(repeatX = 1, repeatY = 1): Texture {
  if (!wood) {
    const size = 512;
    const { ctx, el } = canvas(size);
    const random = seeded(0x7a0d);

    ctx.fillStyle = "#6b452e";
    ctx.fillRect(0, 0, size, size);

    for (let i = 0; i < 26; i += 1) {
      const t = i / 26;
      ctx.strokeStyle = i % 3 === 0 ? "rgba(48,28,17,0.55)" : "rgba(139,96,62,0.42)";
      ctx.lineWidth = 1 + random() * 3;
      ctx.beginPath();
      const spread = 40 + t * 230;
      ctx.moveTo(size / 2 - spread, size + 20);
      ctx.quadraticCurveTo(size / 2, size * 0.1 - t * 120, size / 2 + spread, size + 20);
      ctx.stroke();
    }

    for (let i = 0; i < 160; i += 1) {
      const x = random() * size;
      ctx.strokeStyle = random() > 0.5 ? "rgba(44,26,15,0.28)" : "rgba(158,113,74,0.24)";
      ctx.lineWidth = 0.6 + random() * 1.4;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.bezierCurveTo(x + (random() - 0.5) * 14, size * 0.35, x + (random() - 0.5) * 14, size * 0.7, x, size);
      ctx.stroke();
    }

    for (let i = 0; i < 2200; i += 1) {
      ctx.fillStyle = random() > 0.5 ? "rgba(38,22,13,0.30)" : "rgba(184,138,95,0.18)";
      ctx.fillRect(random() * size, random() * size, 1, 1 + random() * 2);
    }
    const sheen = ctx.createLinearGradient(0, 0, size, 0);
    sheen.addColorStop(0, "rgba(0,0,0,0.22)");
    sheen.addColorStop(0.45, "rgba(255,226,190,0.14)");
    sheen.addColorStop(1, "rgba(0,0,0,0.22)");
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, size, size);

    wood = finish(el, repeatX, repeatY);
  }
  return tiled(wood, repeatX, repeatY);
}

/** Pale veined stone for plinths and pedestals. */
/** High-definition polished Carrara & Calacatta Gold marble for museum pedestals. */
export function plinthStoneTexture(): Texture {
  if (!plinthStone) {
    const size = 1024;
    const { ctx, el } = canvas(size);
    const random = seeded(0x7c49);

    // 1. Luminous warm ivory stone base
    ctx.fillStyle = "#faf5ed";
    ctx.fillRect(0, 0, size, size);

    // 2. Soft translucent mineral clouding
    for (let i = 0; i < 36; i += 1) {
      const cx = random() * size;
      const cy = random() * size;
      const r = 80 + random() * 200;
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
      g.addColorStop(0, random() > 0.4 ? "rgba(255, 252, 246, 0.45)" : "rgba(235, 222, 205, 0.25)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fill();
    }

    // 3. Elegant Calacatta Golden-Amber and Soft Taupe Veins
    const drawVein = (
      startX: number,
      startY: number,
      color: string,
      lineWidth: number,
      steps: number
    ) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = lineWidth;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      let curX = startX;
      let curY = startY;
      ctx.moveTo(curX, curY);

      for (let s = 0; s < steps; s += 1) {
        const nextX = curX + (random() - 0.45) * 60;
        const nextY = curY + (random() * 0.8 + 0.3) * (size / steps);
        const cpx = (curX + nextX) / 2 + (random() - 0.5) * 30;
        const cpy = (curY + nextY) / 2 + (random() - 0.5) * 30;
        ctx.quadraticCurveTo(cpx, cpy, nextX, nextY);

        if (random() > 0.7) {
          const branchX = nextX + (random() - 0.5) * 80;
          const branchY = nextY + (random() - 0.2) * 60;
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(nextX, nextY);
          ctx.lineTo(branchX, branchY);
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(nextX, nextY);
        }

        curX = nextX;
        curY = nextY;
      }
      ctx.stroke();
    };

    // Major flowing primary veins
    for (let v = 0; v < 6; v += 1) {
      const sx = random() * size;
      drawVein(sx, -20, "rgba(195, 168, 138, 0.40)", 3.2, 8);
      drawVein(sx + 3, -15, "rgba(218, 185, 145, 0.55)", 1.6, 8);
    }

    // Delicate micro-veins
    for (let v = 0; v < 10; v += 1) {
      const sx = random() * size;
      const sy = random() * size;
      drawVein(sx, sy, "rgba(180, 155, 130, 0.28)", 0.9, 5);
    }

    // 4. Subtle crystalline flecks
    for (let i = 0; i < 600; i += 1) {
      ctx.fillStyle = random() > 0.5 ? "rgba(255, 255, 255, 0.6)" : "rgba(212, 175, 55, 0.18)";
      ctx.fillRect(random() * size, random() * size, 1.5, 1.5);
    }

    plinthStone = finish(el, 1, 1);
  }
  return plinthStone;
}

export function carpetRunnerTexture(repeatY = 6): Texture {
  if (!carpetColor) {
    const size = 512;
    const { ctx, el } = canvas(size);
    const random = seeded(0xca7);

    ctx.fillStyle = "#5e2a22";
    ctx.fillRect(0, 0, size, size);

    for (let i = 0; i < 30; i += 1) {
      const cx = random() * size;
      const cy = random() * size;
      const radius = 50 + random() * 120;
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
      g.addColorStop(0, random() > 0.5 ? "rgba(122,52,40,0.35)" : "rgba(60,24,20,0.35)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();
    }

    const band = (x: number, width: number, fill: string) => {
      ctx.fillStyle = fill;
      ctx.fillRect(x, 0, width, size);
      ctx.fillRect(size - x - width, 0, width, size);
    };
    band(14, 26, "#3c1a16");
    band(44, 10, "#c9a227");
    band(58, 6, "#8d3f2e");
    band(70, 3, "#d9b45a");

    const medallion = (cy: number, scale: number) => {
      const cx = size / 2;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(scale, scale);
      ctx.strokeStyle = "#d9b45a";
      ctx.lineWidth = 5;
      ctx.beginPath();
      for (let i = 0; i < 16; i += 1) {
        const a = (i / 16) * Math.PI * 2;
        const r = i % 2 === 0 ? 92 : 54;
        const x = Math.cos(a) * r;
        const y = Math.sin(a) * r;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.stroke();
      ctx.fillStyle = "rgba(122,52,40,0.85)";
      ctx.fill();
      ctx.fillStyle = "#8d3f2e";
      ctx.beginPath();
      ctx.arc(0, 0, 42, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#e8c877";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(0, 0, 30, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "#c9a227";
      for (let i = 0; i < 4; i += 1) {
        const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
        ctx.beginPath();
        ctx.ellipse(Math.cos(a) * 118, Math.sin(a) * 118, 15, 8, a, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    };
    medallion(size * 0.25, 0.72);
    medallion(size * 0.75, 0.72);

    ctx.globalAlpha = 0.10;
    for (let y = 0; y < size; y += 2) {
      ctx.fillStyle = y % 4 === 0 ? "#ffffff" : "#000000";
      ctx.fillRect(0, y, size, 1);
    }
    ctx.globalAlpha = 0.07;
    for (let i = 0; i < 5000; i += 1) {
      ctx.fillStyle = random() > 0.5 ? "#ffffff" : "#000000";
      ctx.fillRect(random() * size, random() * size, 1, 2);
    }
    ctx.globalAlpha = 1;

    carpetColor = finish(el, 1, repeatY);
    carpetColor.wrapS = ClampToEdgeWrapping;
    carpetColor.needsUpdate = true;
  }
  return tiled(carpetColor, 1, repeatY);
}

/* ========================================================================
   ATMOSPHERE MAPS
   Small utility maps that carry the scene's light rather than its stone:
   grounding shadows, volumetric shafts, glow pools, and the reflection
   panorama the polished gilding and marble sample.
   ======================================================================== */

let softShadow: Texture | null = null;
let lightShaft: Texture | null = null;
let glowSprite: Texture | null = null;
let envPanorama: Texture | null = null;

/**
 * Radial falloff used as an `alphaMap` for the grounding shadows under columns,
 * plinths and casework.
 *
 * The palace renders without shadow maps by choice, which left every object
 * meeting the marble on a hard, weightless seam. A painted contact patch costs
 * one transparent quad and restores the read of an object standing ON the floor.
 * It is an alpha map, so it is deliberately NOT sRGB: the ramp has to stay linear
 * or the falloff crushes to a hard disc.
 */
export function softShadowTexture(): Texture {
  if (softShadow) return softShadow;
  const size = 128;
  const { ctx, el } = canvas(size);
  ctx.fillStyle = "#000000";
  ctx.fillRect(0, 0, size, size);
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.34, "rgba(255,255,255,0.82)");
  grad.addColorStop(0.66, "rgba(255,255,255,0.28)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  const texture = new CanvasTexture(el);
  texture.colorSpace = NoColorSpace;
  texture.wrapS = ClampToEdgeWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.needsUpdate = true;
  softShadow = texture;
  return texture;
}

/**
 * A spreading beam of light, painted into a rectangle.
 *
 * The obvious way to build a light shaft is an open-ended cone, and it does not
 * work here: a cone has a hard silhouette and a hard base ring, so with additive
 * blending over the pale marble it reads as a flat grey triangle stamped on the
 * wall rather than as haze. The taper is painted instead -- narrow and bright at
 * the top, wide and faint at the bottom, with every row feathered to nothing at
 * its own edges -- and the quad it lives on is turned to face the camera. That
 * leaves no silhouette to give the trick away from any angle.
 *
 * Drawn white over black, so the alpha ramp becomes the brightness ramp directly
 * and additive blending contributes nothing wherever the beam has faded out.
 */
export function lightShaftTexture(): Texture {
  if (lightShaft) return lightShaft;
  const width = 128;
  const height = 256;
  const { ctx, el } = canvas(width, height);
  ctx.fillStyle = "#000000";
  ctx.fillRect(0, 0, width, height);

  const centre = width / 2;
  for (let y = 0; y < height; y++) {
    const t = y / (height - 1);
    // Spread: a tight throat at the source opening out as the beam descends.
    const half = (0.09 + 0.88 * t) * centre;
    // Brightness: falls off down the beam, and eases in over the first few rows so
    // the source end is a soft mouth rather than a cut line.
    const fade = Math.pow(1 - t, 1.7);
    const mouth = Math.min(1, t / 0.06);
    const peak = fade * mouth;
    if (peak <= 0.002) continue;

    const row = ctx.createLinearGradient(centre - half, 0, centre + half, 0);
    row.addColorStop(0, "rgba(255,255,255,0)");
    row.addColorStop(0.28, `rgba(255,255,255,${(peak * 0.45).toFixed(4)})`);
    row.addColorStop(0.5, `rgba(255,255,255,${peak.toFixed(4)})`);
    row.addColorStop(0.72, `rgba(255,255,255,${(peak * 0.45).toFixed(4)})`);
    row.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = row;
    ctx.fillRect(0, y, width, 1);
  }

  const texture = new CanvasTexture(el);
  texture.colorSpace = SRGBColorSpace;
  texture.wrapS = ClampToEdgeWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.needsUpdate = true;
  lightShaft = texture;
  return texture;
}

/**
 * Soft round glow used for the warm pools each sconce and candle cluster throws
 * onto the marble, and for the bloom around flames.
 */
export function glowSpriteTexture(): Texture {
  if (glowSprite) return glowSprite;
  const size = 128;
  const { ctx, el } = canvas(size);
  ctx.fillStyle = "#000000";
  ctx.fillRect(0, 0, size, size);
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.2, "rgba(255,236,196,0.68)");
  grad.addColorStop(0.5, "rgba(255,206,138,0.24)");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  const texture = new CanvasTexture(el);
  texture.colorSpace = SRGBColorSpace;
  texture.wrapS = ClampToEdgeWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.needsUpdate = true;
  glowSprite = texture;
  return texture;
}

/**
 * Equirectangular panorama of the palace's own light, fed through a PMREM so the
 * gilding and polished marble have something to reflect.
 *
 * Every metallic surface here runs at metalness 0.78-0.88. Without an environment
 * a metal has no diffuse term and nothing to mirror, so all of the gold in the
 * palace was rendering as near-black trim. This paints the room the metal is
 * standing in: starfield overhead, warm cream stone at eye level with candle
 * blooms around the horizon, and dark timber-and-carpet below.
 *
 * `flipY` is on for a CanvasTexture, so the top row of the canvas lands at the
 * +Y pole -- the sky goes at the top, as drawn.
 */
export function palaceEnvironmentTexture(): Texture {
  if (envPanorama) return envPanorama;
  const width = 512;
  const height = 256;
  const { ctx, el } = canvas(width, height);
  const rng = seeded(20260831);

  const sky = ctx.createLinearGradient(0, 0, 0, height);
  sky.addColorStop(0, "#0b1231");
  sky.addColorStop(0.26, "#141c3f");
  sky.addColorStop(0.42, "#4c3f43");
  sky.addColorStop(0.5, "#b39374");
  sky.addColorStop(0.56, "#e6cfae");
  sky.addColorStop(0.68, "#c9a17a");
  sky.addColorStop(0.84, "#6d4a34");
  sky.addColorStop(1, "#2a1b12");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, width, height);

  // Faint stars in the upper third: they never resolve in a reflection, but they
  // keep the top light cool and slightly broken rather than a flat blue wash.
  for (let i = 0; i < 220; i++) {
    const x = rng() * width;
    const y = rng() * height * 0.34;
    ctx.fillStyle = `rgba(210, 226, 255, ${0.2 + rng() * 0.5})`;
    ctx.beginPath();
    ctx.arc(x, y, rng() * 1.1 + 0.3, 0, Math.PI * 2);
    ctx.fill();
  }

  // Candle blooms ringing the horizon. These are what a gilded moulding actually
  // catches as it turns, so they are the difference between gold that glints and
  // gold that reads as brown paint.
  for (let i = 0; i < 26; i++) {
    const x = rng() * width;
    const y = height * (0.46 + rng() * 0.16);
    const r = 14 + rng() * 26;
    const bloom = ctx.createRadialGradient(x, y, 0, x, y, r);
    bloom.addColorStop(0, "rgba(255, 236, 190, 0.92)");
    bloom.addColorStop(0.4, "rgba(255, 196, 118, 0.34)");
    bloom.addColorStop(1, "rgba(255, 170, 90, 0)");
    ctx.fillStyle = bloom;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
  }

  // Vertical piers at eye level, so a curved shaft picks up alternating light and
  // shade as the visitor walks past instead of one uniform band.
  ctx.fillStyle = "rgba(60, 40, 26, 0.16)";
  for (let i = 0; i < 14; i++) {
    const x = (i / 14) * width + rng() * 6;
    ctx.fillRect(x, height * 0.44, 9 + rng() * 7, height * 0.24);
  }

  const texture = new CanvasTexture(el);
  texture.mapping = EquirectangularReflectionMapping;
  texture.colorSpace = SRGBColorSpace;
  texture.needsUpdate = true;
  envPanorama = texture;
  return texture;
}

const bannerVariants = new Map<string, Texture>();

/**
 * A hanging cloth banner: woven field, gilded border, a star device, and a
 * swallowtail hem.
 *
 * The upper half of every gallery wall was bare plaster over a nine-and-a-half
 * metre rise -- the largest single surface in the palace and the one carrying the
 * least. Banners are the cheapest thing that fills it honestly: one textured quad
 * each, hung on the solid pier between two arches where a real hall would put them.
 *
 * The hem is cut with the alpha channel rather than with geometry, so the notch and
 * the fringe cost nothing beyond the quad already being drawn.
 */
export function bannerTexture(field: string, accent: string): Texture {
  const key = `${field}|${accent}`;
  const cached = bannerVariants.get(key);
  if (cached) return cached;

  const width = 256;
  const height = 512;
  const { ctx, el } = canvas(width, height);
  const rng = seeded(4711);

  // Hem line: the cloth is square down to here, then cut to a swallowtail.
  const hem = height * 0.86;
  const point = height - 2;

  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(width, 0);
  ctx.lineTo(width, hem);
  ctx.lineTo(width * 0.5, point);
  ctx.lineTo(0, hem);
  ctx.closePath();
  ctx.clip();

  const cloth = ctx.createLinearGradient(0, 0, width, height);
  cloth.addColorStop(0, field);
  cloth.addColorStop(0.5, accent);
  cloth.addColorStop(1, field);
  ctx.fillStyle = cloth;
  ctx.fillRect(0, 0, width, height);

  // Weave. Vertical warp threads plus scattered slubs: enough irregularity that the
  // cloth does not read as a flat card at the distance it is actually seen from.
  for (let x = 0; x < width; x += 2) {
    ctx.fillStyle = `rgba(0,0,0,${(0.05 + rng() * 0.06).toFixed(3)})`;
    ctx.fillRect(x, 0, 1, height);
  }
  for (let i = 0; i < 420; i++) {
    ctx.fillStyle = `rgba(255,235,200,${(rng() * 0.05).toFixed(3)})`;
    ctx.fillRect(rng() * width, rng() * height, 1 + rng() * 3, 1);
  }

  // Folds, so the light down the banner is uneven the way hanging cloth is.
  for (let i = 0; i < 5; i++) {
    const fx = (i + 0.5) * (width / 5) + (rng() - 0.5) * 12;
    const fold = ctx.createLinearGradient(fx - 22, 0, fx + 22, 0);
    fold.addColorStop(0, "rgba(0,0,0,0.16)");
    fold.addColorStop(0.5, "rgba(255,225,185,0.11)");
    fold.addColorStop(1, "rgba(0,0,0,0.16)");
    ctx.fillStyle = fold;
    ctx.fillRect(fx - 22, 0, 44, height);
  }

  // Gilded border, following the swallowtail rather than boxing it in.
  ctx.strokeStyle = "#d9b45a";
  ctx.lineWidth = 7;
  ctx.beginPath();
  ctx.moveTo(11, 6);
  ctx.lineTo(width - 11, 6);
  ctx.lineTo(width - 11, hem - 6);
  ctx.lineTo(width * 0.5, point - 12);
  ctx.lineTo(11, hem - 6);
  ctx.closePath();
  ctx.stroke();
  ctx.strokeStyle = "rgba(255, 232, 176, 0.5)";
  ctx.lineWidth = 2;
  ctx.stroke();

  // Eight-pointed star device, echoing the medallions woven into the hall runner so
  // the banners read as part of the same house rather than as decoration.
  const cx = width / 2;
  const cy = height * 0.4;
  const drawStar = (outer: number, inner: number, fill: string) => {
    ctx.beginPath();
    for (let i = 0; i < 16; i++) {
      const angle = (i / 16) * Math.PI * 2 - Math.PI / 2;
      const radius = i % 2 === 0 ? outer : inner;
      const px = cx + Math.cos(angle) * radius;
      const py = cy + Math.sin(angle) * radius;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
  };
  drawStar(74, 28, "rgba(0,0,0,0.28)");
  drawStar(70, 26, "#d9b45a");
  drawStar(40, 15, "#f3dc9d");

  ctx.beginPath();
  ctx.arc(cx, cy, 15, 0, Math.PI * 2);
  ctx.fillStyle = field;
  ctx.fill();
  ctx.lineWidth = 3;
  ctx.strokeStyle = "#f0d493";
  ctx.stroke();

  // Fringe along the hem.
  ctx.strokeStyle = "rgba(226, 190, 116, 0.85)";
  ctx.lineWidth = 2;
  for (let x = 6; x < width - 6; x += 6) {
    const t = Math.abs(x - cx) / cx;
    const top = hem - 6 + (1 - t) * (point - hem);
    ctx.beginPath();
    ctx.moveTo(x, top);
    ctx.lineTo(x, top + 7 + rng() * 4);
    ctx.stroke();
  }

  const texture = new CanvasTexture(el);
  texture.colorSpace = SRGBColorSpace;
  texture.wrapS = ClampToEdgeWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.anisotropy = 8;
  texture.needsUpdate = true;
  bannerVariants.set(key, texture);
  return texture;
}
