type Rect = Pick<DOMRect, 'left' | 'right' | 'top' | 'bottom' | 'width' | 'height'>
type Placement = { left: number; top: number; width: number; height: number }

/** Search near the trigger; only its own generated image is an obstacle. */
export function cloneReferencePlacement(trigger: Rect, image: Rect, viewport: { width: number; height: number }): Placement | null {
  const gap = 8
  const width = Math.min(244, viewport.width - gap * 2)
  const fullHeight = Math.min(244, viewport.height - gap * 2)
  if (width < 96 || fullHeight < 96) return null
  const overlaps = (a: Placement, b: Rect) => a.left < b.right && a.left+a.width > b.left && a.top < b.bottom && a.top+a.height > b.top
  const heights = new Set([fullHeight, viewport.height-trigger.bottom-gap*2, image.top-gap*2])
  let best: Placement | null = null
  let bestScore = Infinity
  for (const height of heights) {
    if (height < 120 || height > fullHeight) continue
    const xs = [trigger.right+gap, trigger.left-width-gap, trigger.left+trigger.width/2-width/2, image.right+gap, image.left-width-gap]
    const ys = [trigger.top+trigger.height/2-height/2, trigger.bottom+gap, trigger.top-height-gap, image.bottom+gap, image.top-height-gap]
    for (const x of xs) for (const y of ys) {
      const candidate = { left: Math.max(gap,Math.min(x,viewport.width-width-gap)), top: Math.max(gap,Math.min(y,viewport.height-height-gap)), width, height }
      if (overlaps(candidate,image) || overlaps(candidate,trigger)) continue
      const dx = Math.max(candidate.left-trigger.right,trigger.left-candidate.left-width,0)
      const dy = Math.max(candidate.top-trigger.bottom,trigger.top-candidate.top-height,0)
      const centerDistance = Math.hypot(candidate.left+width/2-trigger.left-trigger.width/2,candidate.top+height/2-trigger.top-trigger.height/2)
      // Prefer a readable preview, but allow a smaller nearby one at viewport edges.
      const score = Math.hypot(dx,dy)+(fullHeight-height)*0.5+centerDistance*0.001
      if (score < bestScore) { best = candidate; bestScore = score }
    }
  }
  return best
}
