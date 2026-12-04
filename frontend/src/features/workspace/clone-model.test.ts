import { describe, expect, it } from 'vitest'
import { cloneDefaults, cloneLanguages, cloneRatios, productLink, supportedProductLink } from './clone-model'

describe('clone settings and links', () => {
  it('uses the approved defaults and complete settings', () => {
    expect(cloneDefaults()).toMatchObject({ clone_mode: 'faithful', output_language: '保持原文', aspect_ratio: '1:1', model_preference: 'speed' })
    expect(cloneLanguages).toContain('自定义')
    expect(cloneLanguages).toContain('无文字')
    expect(cloneRatios).toEqual(['reference', '1:1', '3:4', '9:16', '16:9', '970:600', '1464:600', '600:450'])
  })
  it('extracts a single shared link and rejects ambiguous inputs', () => {
    expect(productLink('看看这个商品 https://item.taobao.com/item.htm?id=123 分享')).toContain('id=123')
    expect(() => productLink('https://a.com https://b.com')).toThrow()
    expect(() => productLink('不是网址')).toThrow()
  })
  it('checks domain boundaries rather than text substrings', () => {
    const sites = { amazon: ['amazon.com'], taobao: ['taobao.com', 'tb.cn'] }
    expect(supportedProductLink('https://www.amazon.com/dp/123', sites)).toBe(true)
    for (const url of ['https://amazon.com.evil.com', 'https://evilamazon.com', 'https://example.com/?url=amazon.com']) {
      expect(supportedProductLink(url, sites)).toBe(false)
    }
  })
})
