/** Shell navigation interaction modes (theme Phase T3/T4). */
export type NavMode = 'drawer' | 'hover' | 'pinned'

/** Default pointer-leave close delay; skipped when reduced motion is preferred. */
export const NAV_CLOSE_DELAY_MS = 220

/**
 * Resolve nav mode from viewport + pointer capability.
 * - Mobile: drawer (hamburger)
 * - Desktop + fine hover: edge hover open/close
 * - Desktop + touch: pinned sidebar
 */
export function resolveNavMode(isDesktop: boolean, canHover: boolean): NavMode {
  if (!isDesktop) return 'drawer'
  if (canHover) return 'hover'
  return 'pinned'
}

/** Hover close delay — instant under prefers-reduced-motion. */
export function navCloseDelayMs(preferReducedMotion: boolean): number {
  return preferReducedMotion ? 0 : NAV_CLOSE_DELAY_MS
}

/** Overlay modes hide nav when closed and should not trap page scroll (except drawer). */
export function isOverlayNavMode(mode: NavMode): boolean {
  return mode === 'drawer' || mode === 'hover'
}
