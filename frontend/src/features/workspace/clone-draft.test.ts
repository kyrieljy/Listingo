import { describe, expect, it } from 'vitest'
import type { Asset } from '../../api/client'
import { newCloneDraft, cloneReferences, cloneReady, cloneTaskParams, reconcileCloneSelection } from './clone-draft'
import { productLinks } from './clone-model'
const asset=(id:string,sha256=id)=>({id,sha256,url:`/${id}.png`} as unknown as Asset)
describe('product-based clone drafts',()=>{
 it('splits mixed separators without splitting a URL query value',()=>{
  expect(productLinks('https://amazon.com/dp/B012345678,https://temu.com/g-1.html；\nhttps://detail.1688.com/offer/1.html')).toHaveLength(3)
  expect(productLinks('https://item.taobao.com/item.htm?id=1&x=a,b')).toHaveLength(1)
 })
 it('merges links and removes repeated image contents without a twelve-image limit',()=>{
  const d=newCloneDraft();d.imports=[{id:'one',status:'succeeded',source_url:'a',title:'',error:null,error_code:null,assets:Array.from({length:15},(_,i)=>asset(String(i)))},{id:'two',status:'succeeded',source_url:'b',title:'',error:null,error_code:null,assets:[asset('another-id','0')]}]
  expect(cloneReferences(d)).toHaveLength(15)
  d.selected=cloneReferences(d).map(a=>a.id);d.products=[asset('p1'),asset('p2'),asset('p3')]
  expect(cloneReady(d)).toBe(true)
  expect(cloneTaskParams(d).product_asset_ids).toEqual(['p1','p2','p3'])
  expect(cloneTaskParams(d).import_ids).toEqual(['one','two'])
  d.products.push(asset('fourth'));expect(cloneReady(d)).toBe(false)
 })
 it('blocks submission during parsing and permits successful images alongside failed links',()=>{
  const d=newCloneDraft();d.imports=[{id:'one',status:'running',assets:[],source_url:'a',title:'',error:null,error_code:null}]
  expect(cloneReady(d)).toBe(false)
  d.imports[0]!.status='failed';d.imports.push({id:'two',status:'succeeded',assets:[asset('r')],source_url:'b',title:'',error:null,error_code:null});d.selected=['r']
  expect(cloneReady(d)).toBe(true);expect(cloneTaskParams(d).import_ids).toEqual(['two'])
 })
 it('leaves new variant-only images unchecked and preserves a manual choice on refresh',()=>{
  const draft=newCloneDraft()
  const source={id:'temu',status:'partial_failed',source_url:'https://www.temu.com/us/item-g-1234.html',
    title:'样本',error:null,error_code:null,assets:[asset('main'),{...asset('blue'),variant_only:true,variant_labels:['蓝色','蓝色大号']}]}
  expect(reconcileCloneSelection(draft,[source])).toEqual(['main'])
  draft.imports=[source];draft.selected=['main','blue']
  expect(reconcileCloneSelection(draft,[{...source,assets:[asset('main'),
    {...asset('new-blue','blue'),variant_only:true,variant_labels:['蓝色','蓝色大号']}]}])).toEqual(['main','new-blue'])
 })

})
