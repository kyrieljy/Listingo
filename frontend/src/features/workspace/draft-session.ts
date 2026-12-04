import { onBeforeUnmount, watch } from 'vue'

/** In-memory work belongs to one account and one task lifetime. */
export function useDraftSession(account: () => string | undefined) {
  let revision = 0
  let alive = true
  const invalidate = () => { revision++ }
  watch(account, invalidate, { flush: 'sync' })
  onBeforeUnmount(() => { alive = false; invalidate() })
  return {
    invalidate,
    checkpoint() {
      const startedAt = revision
      const owner = account()
      return () => alive && revision === startedAt && account() === owner
    },
  }
}

export function clearLegacyCloneDrafts(storage?: Storage): void {
  try {
    const target = storage ?? window.localStorage
    const keys = Array.from({ length: target.length }, (_, index) => target.key(index))
    for (const key of keys) if (key?.startsWith('listingo-clone-')) target.removeItem(key)
  } catch { /* Draft cleanup must not prevent the workspace from opening. */ }
}
