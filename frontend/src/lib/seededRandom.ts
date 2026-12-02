/**
 * Return a stable pseudo-random value in [0, 1) for an integer seed.
 * This keeps procedural visuals deterministic across React renders and SSR.
 */
export function seededRandom(seed: number): number {
  let value = seed | 0
  value = Math.imul(value ^ (value >>> 16), 0x45d9f3b)
  value = Math.imul(value ^ (value >>> 16), 0x45d9f3b)
  value = value ^ (value >>> 16)
  return (value >>> 0) / 0x1_0000_0000
}
