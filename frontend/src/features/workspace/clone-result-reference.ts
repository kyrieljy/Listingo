import type { Job, JobItem } from '../../api/client'

export function cloneResultReferenceId(job: Job, item: JobItem): string | null {
  const index = item.index - 1
  if (!Number.isInteger(index) || index < 0) return null
  const ids = job.params.reference_asset_ids
  if (Array.isArray(ids) && typeof ids[index] === 'string' && ids[index]) return ids[index]
  const assets = job.params.reference_assets
  const asset: unknown = Array.isArray(assets) ? assets[index] : null
  return asset && typeof asset === 'object' && 'id' in asset && typeof asset.id === 'string' && asset.id ? asset.id : null
}

export function cloneReferencePreviewUrl(id: string, large = false): string {
  return `/api/v1/clone/reference-preview/${encodeURIComponent(id)}${large ? '?original=true' : ''}`
}
