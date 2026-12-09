// The sidebar's width before the guest drags it: 56% of the screen, at least 420px (owner
// 2026-11-28; it was 40% and at least 360px). The page caps it at 94% of the screen.
export const defaultSidebarWidth = (viewportWidth: number) =>
  Math.max(420, Math.round(viewportWidth * 0.56))
