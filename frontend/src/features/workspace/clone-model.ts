export const cloneLanguages = ['保持原文', '英文', '中文', '俄语', '西语', '德语', '日语', '韩语', '葡萄牙语', '印尼语', '泰语', '无文字', '自定义']
export const cloneRatios = ['reference', '1:1', '3:4', '9:16', '16:9', '970:600', '1464:600', '600:450']
export function cloneDefaults() {
  return { clone_mode: 'faithful', output_language: '保持原文', custom_language: '', aspect_ratio: '1:1', model_preference: 'speed' as 'speed' | 'quality', extra_requirements: '' }
}

export const maxCloneRequirementsLength = 4000

export function mergeCloneRequirements(requirements: string, legacySellingPoints = ''): string {
  if (!legacySellingPoints.trim()) return requirements
  return [requirements.trim(), `商品卖点：${legacySellingPoints.trim()}`].filter(Boolean).join('\n\n')
}
export function productLink(text: string): string {
  const links = text.trim().match(/https?:\/\/[^\s<>"'，。；）】]+/g) ?? []
  if (links.length !== 1) throw new Error('请输入一个有效的商品链接')
  const url = new URL(links[0]!)
  if (url.username || url.password || (url.port && !['80', '443'].includes(url.port))) throw new Error('请输入有效的商品链接')
  return url.href
}
export function supportedProductLink(url: string, sites: Record<string, string[]>): boolean {
  const host = new URL(url).hostname.toLowerCase().replace(/\.$/, '')
  return Object.values(sites).flat().some(domain => host === domain || host.endsWith(`.${domain}`))
}

export const maxLinksPerCloneTask = 100

function productLinkEntries(text: string): string[] {
  return text.trim().split(/[\r\n]+|[,;，；]\s*(?=https?:\/\/)/).map(part => part.trim()).filter(Boolean)
}

export function productLinkCount(text: string): number {
  return productLinkEntries(text).length
}

export function productLinks(text: string): string[] {
  const parts = productLinkEntries(text)
  if (!parts.length) throw new Error('请填写商品参考链接')
  return parts.map(part => productLink(part.replace(/[,;，；]+$/, '')))
}
