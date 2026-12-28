/**
 * Shared "the visitor is driving the camera" signal for the palace render loop.
 *
 * The scene renders on demand at a capped idle rate, which keeps a still gallery
 * cheap. That cap is wrong during navigation: pointer-lock mouse movement arrives
 * at 125-1000 Hz, so sampling it 30 times a second makes a fast turn resolve in
 * visible steps and gives walking a sticky, stop-start feel. Anything that drives
 * the camera calls `markPalaceInteraction`, and the scheduler runs uncapped until
 * the deadline passes.
 *
 * This lives in its own module because the scheduler (PalaceCanvas) and the camera
 * controller (PalaceWorld) both need it, and PalaceCanvas already imports
 * PalaceWorld - importing back would make the two modules circular.
 */

const interaction = { activeUntil: 0 };

/** Grace period after the last input, covering key repeat gaps and deceleration. */
export const INTERACTION_GRACE_MS = 500;

export function markPalaceInteraction(durationMs: number = INTERACTION_GRACE_MS): void {
  const until = performance.now() + durationMs;
  if (until > interaction.activeUntil) interaction.activeUntil = until;
}

export function isPalaceNavigating(now: number): boolean {
  return now < interaction.activeUntil;
}

/** Test/reset hook: drops any in-flight navigation deadline. */
export function resetPalaceInteraction(): void {
  interaction.activeUntil = 0;
}
