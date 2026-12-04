// @vitest-environment jsdom
import { defineComponent, reactive } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { clearLegacyCloneDrafts, useDraftSession } from './draft-session'

describe('draft session lifetime', () => {
  it('rejects callbacks after a new task, account change, and unmount', () => {
    const auth = reactive({ id: 'first' as string | undefined })
    let session!: ReturnType<typeof useDraftSession>
    const host = mount(defineComponent({ setup() { session = useDraftSession(() => auth.id); return () => null } }))
    const first = session.checkpoint()
    expect(first()).toBe(true)
    session.invalidate()
    expect(first()).toBe(false)
    const second = session.checkpoint()
    auth.id = undefined
    auth.id = 'first'
    expect(second()).toBe(false)
    const third = session.checkpoint()
    host.unmount()
    expect(third()).toBe(false)
  })

  it('cleans only legacy clone drafts, including those for other accounts', () => {
    localStorage.clear()
    for (const key of ['listingo-clone-first','listingo-clone-batch-first','listingo-clone-second','listingo.avatar.first','unrelated']) localStorage.setItem(key,'saved')
    clearLegacyCloneDrafts(localStorage)
    expect(Object.keys(localStorage).sort()).toEqual(['listingo.avatar.first','unrelated'])
  })

  it('does not block opening when browser storage is unavailable', () => {
    expect(() => clearLegacyCloneDrafts({ get length() { throw new Error('blocked') } } as unknown as Storage)).not.toThrow()
  })
})
