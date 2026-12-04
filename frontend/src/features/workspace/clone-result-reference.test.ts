import { describe, expect, it } from 'vitest'
import type { Job, JobItem } from '../../api/client'
import { cloneReferencePreviewUrl, cloneResultReferenceId } from './clone-result-reference'

describe('clone result reference mapping', () => {
  const job = (params: Record<string, unknown>) => ({ params } as Job)
  const item = (index: number) => ({ index, versions: [] } as unknown as JobItem)

  it('uses the one-based generation index independently of visible item order or version', () => {
    const result = job({ reference_asset_ids: ['first', 'second', 'third'] })
    const visible = [item(3), item(1)]
    expect(visible.map(row => cloneResultReferenceId(result,row))).toEqual(['third','first'])
    expect(cloneResultReferenceId(result,{...visible[0]!,current_version_id:'another-version'})).toBe('third')
  })

  it('supports historical jobs with serialized reference assets', () => {
    expect(cloneResultReferenceId(job({reference_assets:[{id:'old-reference'}]}),item(1))).toBe('old-reference')
  })

  it('does not substitute a different reference for missing data', () => {
    expect(cloneResultReferenceId(job({reference_asset_ids:['only']}),item(2))).toBeNull()
    expect(cloneResultReferenceId(job({reference_assets:[null]}),item(1))).toBeNull()
    expect(cloneResultReferenceId(job({}),item(0))).toBeNull()
  })

  it('reuses the protected reference preview route for thumbnails and large previews', () => {
    expect(cloneReferencePreviewUrl('asset/id')).toBe('/api/v1/clone/reference-preview/asset%2Fid')
    expect(cloneReferencePreviewUrl('asset',true)).toBe('/api/v1/clone/reference-preview/asset?original=true')
  })
})
