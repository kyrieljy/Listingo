// @vitest-environment jsdom
import { defineComponent } from 'vue'
import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import CloneReferenceHover from './CloneReferenceHover.vue'

const rectangle = (left: number, top: number, width: number, height: number) => ({ left, top, width, height, right: left+width, bottom: top+height } as DOMRect)

describe('clone reference hover placement', () => {
  afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML='' })
  it.each([960,620])('stays with the current button despite neighboring images at viewport height %i', async height => {
    vi.stubGlobal('innerWidth',1720)
    vi.stubGlobal('innerHeight',height)
    const host=mount(defineComponent({components:{CloneReferenceHover},template:'<div class="clone-result-workspace"><article class="result-card"><div class="result-image-frame"/><CloneReferenceHover reference-id="current" :disabled="false"/></article><article class="result-card"><div class="result-image-frame"/></article></div>'}),{
      attachTo:document.body,
      global:{stubs:{ReferencePreviewImage:true}},
    })
    const images=host.findAll('.result-image-frame')
    vi.spyOn(host.get('.result-card').element,'getBoundingClientRect').mockReturnValue(rectangle(900,100,350,460))
    vi.spyOn(images[0]!.element,'getBoundingClientRect').mockReturnValue(rectangle(900,100,350,400))
    vi.spyOn(images[1]!.element,'getBoundingClientRect').mockReturnValue(rectangle(900,550,350,400))
    const button=host.get('button[aria-label="预览"]')
    vi.spyOn(button.element,'getBoundingClientRect').mockReturnValue(rectangle(1170,510,28,28))
    await button.trigger('mouseenter')
    const popup=document.querySelector<HTMLElement>('.clone-reference-hover')!
    expect(popup.style.left).toBe(height===960 ? '1062px' : '1258px')
    expect(parseFloat(popup.style.left)>=1250 || parseFloat(popup.style.top)>=500).toBe(true)
    expect(parseFloat(popup.style.top)+parseFloat(popup.style.height)).toBeLessThanOrEqual(height)
    await button.trigger('mouseleave')
    expect(document.querySelector('.clone-reference-hover')).toBeNull()
    host.unmount()
  })
})
