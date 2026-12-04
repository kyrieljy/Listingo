import { api, type Asset } from '../../api/client'
export type CloneImportTask = { id: string; status: string; source_url: string; site?: string; variant_options?: string[] | null; title: string; assets: Asset[]; error: string | null; error_code: string | null; can_retry_unbilled?: boolean; resolved_url?: string|null; warnings?: {code:string;message:string;asset_ids?:string[]}[] }
export type CloneDraft = { id: string; name: string; links: string; imports: CloneImportTask[]; products: Asset[]; selected: string[]; overrides: Record<string,string>; overridesOpen: boolean; confirmed: boolean }
export function newCloneDraft(): CloneDraft {
  return { id: crypto.randomUUID(), name: '', links: '', imports: [], products: [], selected: [], overrides: {}, overridesOpen: false, confirmed: false }
}
export function cloneReferences(draft: CloneDraft): Asset[] {
  const seen = new Set<string>()
  return draft.imports.flatMap(i => i.assets).filter(asset => {
    const key = cloneAssetKey(asset)
    if (seen.has(key)) return false
    seen.add(key); return true
  })
}
export function cloneAssetKey(asset: Asset): string { return asset.sha256 || asset.id }
// Reconcile by content, including previously deselected photos whose asset IDs changed.
export function reconcileCloneSelection(before: CloneDraft, imports: CloneImportTask[]): string[] {
  const old = new Map(cloneReferences(before).map(a => [cloneAssetKey(a), before.selected.includes(a.id)]))
  return cloneReferences({ ...before, imports }).filter(a => old.get(cloneAssetKey(a)) ?? !a.variant_only).map(a => a.id)
}
export function cloneParsing(draft: CloneDraft): boolean { return draft.imports.some(i => ['queued','running'].includes(i.status)) }
export function cloneReady(draft: CloneDraft): boolean { return !cloneParsing(draft) && draft.selected.length > 0 && draft.selected.every(id => cloneReferences(draft).some(a => a.id === id)) && draft.products.length <= 3 }
export function cloneTaskParams(draft: CloneDraft) {
  return { import_ids: draft.imports.filter(i => ['succeeded','partial_failed'].includes(i.status)).map(i => i.id), reference_asset_ids: draft.selected, product_asset_ids: draft.products.map(a => a.id) }
}
export async function trackCloneSelection(draft:CloneDraft) {
  const params=cloneTaskParams(draft)
  if(!params.import_ids.length)return
  try{await api.post('/clone/imports/selection',{import_ids:params.import_ids,selected_ids:params.reference_asset_ids})}catch{/* Analytics must not block generation. */}
}
