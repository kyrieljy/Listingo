// @vitest-environment jsdom
import { defineComponent, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import CloneSourceEditor from './CloneSourceEditor.vue'
import { newCloneDraft, cloneReady } from './clone-draft'
import type { Asset } from '../../api/client'
import { Modal } from 'ant-design-vue'
const upload=vi.hoisted(()=>vi.fn())
const apiMock=vi.hoisted(()=>({get:vi.fn(),post:vi.fn()}))
vi.mock('../../api/client',()=>({api:apiMock,uploadAsset:upload}))
vi.mock('../auth/auth-store',()=>({useAuthStore:()=>({isAuthenticated:true})}))
vi.mock('./clone-import-consent',()=>({confirmCloneImport:vi.fn(async()=> 'test-consent')}))
vi.mock('./CloneProductHint.vue',()=>({default:{template:'<span />'}}))
vi.mock('ant-design-vue',()=>({Modal:{info:vi.fn()},message:{warning:vi.fn()}}))
describe('clone product upload',()=>{
 it('does not attach an old upload response to a new draft',async()=>{
  let finish!: (asset:Asset)=>void
  upload.mockReset();upload.mockReturnValue(new Promise(resolve=>{finish=resolve}))
  const state=ref(newCloneDraft())
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:state}},template:'<CloneSourceEditor v-model="draft" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  const input=wrapper.get('input[type=file]')
  Object.defineProperty(input.element,'files',{configurable:true,value:[new File(['test'],'old.png',{type:'image/png'})]})
  await input.trigger('change')
  state.value=newCloneDraft();await flushPromises()
  finish({id:'old',url:'/old.png'} as Asset);await flushPromises()
  expect(state.value.products).toEqual([])
  expect(wrapper.get('input[type=file]').attributes('disabled')).toBeUndefined()
  wrapper.unmount()
 })
 it('retains three consecutive upload responses and blocks a fourth image',async()=>{
  upload.mockReset();upload.mockImplementation(async(file:File)=>({id:file.name,url:`/${file.name}`}))
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(newCloneDraft())}},template:'<CloneSourceEditor v-model="draft" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  const input=wrapper.get('input[type=file]')
  Object.defineProperty(input.element,'files',{configurable:true,value:[1,2,3].map(i=>new File(['test'],`angle${i}.png`,{type:'image/png'}))})
  await input.trigger('change');await flushPromises()
  expect(wrapper.vm.draft.products.map(p=>p.id)).toEqual(['angle1.png','angle2.png','angle3.png'])
  expect(upload).toHaveBeenCalledTimes(3)
  expect(wrapper.find('input[type=file]').exists()).toBe(false)
  wrapper.unmount()
 })
})

describe('clone link mapping and restoration',()=>{
 it('refreshes retry eligibility for a saved failed task even when the draft saved false', async()=>{
  const draft=newCloneDraft()
  const failed={id:'known-service-failure',status:'failed',source_url:'https://detail.tmall.com/item.htm?id=1007609262839',title:'',assets:[],error:'EveryInfra 返回失败',error_code:'EVERYINFRA_HTTP_200',can_retry_unbilled:false}
  draft.imports=[failed]
  apiMock.get.mockImplementation(async(path:string)=>({data:path==='/clone/sites'?{}:{...failed,error_code:'EVERYINFRA_SERVICE_ERROR',can_retry_unbilled:true}}))
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(draft)}},template:'<CloneSourceEditor v-model="draft" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  await flushPromises()
  expect(wrapper.find('[aria-label="重试解析"]').exists()).toBe(true)
  expect(apiMock.get).toHaveBeenCalledWith('/clone/imports/known-service-failure')
  wrapper.unmount()
 })

 it.each(['single','batch'] as const)('blocks 101 links and allows 100 in %s',async(entry)=>{
  apiMock.post.mockReset().mockResolvedValue({data:[]})
  const wrapper=galleryHost(entry)
  const input=wrapper.get('textarea')
  const button=wrapper.get('.clone-parse')
  const links=Array.from({length:101},(_,i)=>`https://www.amazon.com/dp/B${String(i).padStart(9,'0')}`)
  await input.setValue(links.join('；\n'))
  expect(input.attributes('aria-invalid')).toBe('true')
  expect(wrapper.text()).toContain('最多解析 100 条')
  expect(button.attributes('disabled')).toBeDefined()
  await button.trigger('click')
  expect(apiMock.post).not.toHaveBeenCalled()

  const accepted=links.slice(0,100).join('；\n')
  await input.setValue(accepted)
  expect(wrapper.text()).toContain('100 / 100 条链接')
  expect(button.attributes('disabled')).toBeUndefined()
  await button.trigger('click')
  await flushPromises()
  expect(apiMock.post).toHaveBeenCalledOnce()
  expect(apiMock.post).toHaveBeenCalledWith('/clone/imports/bulk',{links:accepted,entry,consent_version:'test-consent'})
  wrapper.unmount()
 })

 it('shows the standard error for an unsupported redirect discovered asynchronously',async()=>{
  vi.useFakeTimers();vi.mocked(Modal.info).mockClear();apiMock.get.mockReset()
  const draft=newCloneDraft();draft.imports=[{id:'redirect',status:'queued',source_url:'https://www.amazon.com/dp/B000000001',title:'',assets:[],error:null,error_code:null}]
  apiMock.get.mockImplementation(async(path:string)=>({data:path==='/clone/sites'?{amazon:['amazon.com','amazon.co.uk','amazon.de','amazon.co.jp','amazon.com.br']}:{...draft.imports[0],status:'failed',error_code:'UNSUPPORTED_SITE',error:'跳转到其他国家或不支持的站点'}}))
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(draft)}},template:'<CloneSourceEditor v-model="draft" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  try {
   await vi.advanceTimersByTimeAsync(1600);await flushPromises()
   expect(wrapper.text()).toContain('解析失败，链接失效或者暂不支持该平台')
   expect(wrapper.find('.source-support p').text()).toBe('亚马逊')
   await vi.advanceTimersByTimeAsync(5000)
   expect(Modal.info).not.toHaveBeenCalled()
  } finally {wrapper.unmount();vi.useRealTimers()}
 })
 it.each(['single','batch'] as const)('restores only the title and images in %s without a network action',async(entry)=>{
  apiMock.post.mockClear()
  const draft=newCloneDraft()
  draft.imports=[{id:'mapped',status:'succeeded',source_url:'https://www.amazon.com/dp/B00PIZ8FOA',resolved_url:'https://www.amazon.com/dp/B072MPKF5X',title:'Kong Classic Medium Pack of 2',error:null,error_code:null,warnings:[{code:'ASIN_NORMALIZED',message:'该链接已映射到当前商品，请核对名称和参考图。'}],assets:[{id:'r1',url:'/r1.png'},{id:'r2',url:'/r2.png'}] as Asset[]}]
  draft.selected=['r1','r2']
  draft.imports[0]!.warnings!.push({code:'LOW_RESOLUTION',message:'已保留低分辨率原图，生成效果可能受影响。',asset_ids:['r2']})
  const restored=JSON.parse(JSON.stringify(draft))
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(restored),entry}},template:'<CloneSourceEditor v-model="draft" :entry="entry" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  await flushPromises()
  expect(wrapper.get('.source-link-header').text()).toBe('Kong Classic Medium Pack of 2')
  expect(wrapper.findAll('.source-link-scroll a')).toHaveLength(1)
  expect(wrapper.get('.source-link-header a').attributes('href')).toBe(draft.imports[0]!.source_url)
  expect(wrapper.find('.reference-variant-filter').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('该链接已映射到当前商品')
  expect(wrapper.findAll('.reference-images img[alt="预览参考图"]')).toHaveLength(2)
  expect(wrapper.text()).not.toContain('低分辨率')
  expect(wrapper.text()).toContain('Kong Classic Medium Pack of 2')
  expect(cloneReady(wrapper.vm.draft)).toBe(true)
  expect(apiMock.post).not.toHaveBeenCalled()
  wrapper.unmount()
 })

 it('renders unavailable-link guidance and tolerates old records without warning fields',async()=>{
  const draft=newCloneDraft()
  draft.imports=[{id:'old',status:'failed',source_url:'https://www.amazon.com/dp/B00B7GV8O2',title:'',assets:[],error_code:'NOT_FOUND',error:'该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。'}]
  const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(draft)}},template:'<CloneSourceEditor v-model="draft" />'})
  const wrapper=mount(Host,{global:{stubs:{'a-modal':true}}})
  await flushPromises()
  expect(wrapper.text()).toContain('解析失败，链接失效或者暂不支持该平台')
  expect(wrapper.find('[role=status]').exists()).toBe(false)
  expect(cloneReady(wrapper.vm.draft)).toBe(false)
  wrapper.unmount()
 })
})

const ModalStub=defineComponent({props:['open','title'],emits:['cancel'],template:'<div v-if="open" class="test-modal"><h2>{{title}}</h2><button class="modal-close" @click="$emit(\'cancel\')">关闭</button><slot/><slot name="footer"/></div>'})
function galleryHost(entry:'single'|'batch'='single') {
 const draft=newCloneDraft();draft.confirmed=true
 draft.imports=[{id:'one',status:'succeeded',source_url:'https://www.amazon.com/dp/B000000001',title:'商品一',assets:[{id:'a',url:'/a.png',sha256:'same'},{id:'b',url:'/b.png',sha256:'other'}] as Asset[],error:null,error_code:null},{id:'two',status:'succeeded',source_url:'https://www.amazon.com/dp/B000000002',title:'商品二',assets:[{id:'duplicate',url:'/copy.png',sha256:'same'}] as Asset[],error:null,error_code:null}]
 draft.selected=['a']
 const Host=defineComponent({components:{CloneSourceEditor},setup(){return{draft:ref(draft),entry}},template:'<CloneSourceEditor v-model="draft" :entry="entry"/>'})
 return mount(Host,{global:{stubs:{'a-modal':ModalStub}}})
}
function buttonWith(wrapper:ReturnType<typeof galleryHost>,text:string) {return wrapper.findAll('button').find(b=>b.text()===text)!}

it('marks a previously selected history image and toggles it when clicked again', async()=>{
 const wrapper=galleryHost()
 try {
  const assets=[{id:'uploaded',url:'/uploaded.png'},{id:'unselected',url:'/unselected.png'}] as Asset[]
  wrapper.vm.draft={...wrapper.vm.draft,products:[assets[0]!]}
  apiMock.get.mockImplementation(async(path:string)=>({data:path==='/clone/assets'?assets:{}}))
  await buttonWith(wrapper,'历史图片').trigger('click')
  await flushPromises()
  const dialog=wrapper.get('.test-modal')
  const first=dialog.get('[aria-label="商品图 1"]')
  expect(first.attributes('aria-pressed')).toBe('true')
  expect(first.find('.source-history-check').exists()).toBe(true)
  await first.trigger('click')
  expect(first.attributes('aria-pressed')).toBe('false')
  expect(first.find('.source-history-check').exists()).toBe(false)
  expect(wrapper.vm.draft.products).toEqual([])
  await first.trigger('click')
  expect(first.attributes('aria-pressed')).toBe('true')
  expect(dialog.text()).toContain('已选 1 / 3 张')
 } finally {wrapper.unmount()}
})

describe('grouped reference gallery',()=>{
 it.each(['single','batch'] as const)('keeps parsed photos and selection while changing link text in %s',async(entry)=>{
  const wrapper=galleryHost(entry)
  try {
   const previous=wrapper.vm.draft.imports
   const input=wrapper.get('textarea[aria-label="参考链接"]')
   const link='https://detail.1688.com/offer/915539170209.html'
   const edited=previous.map(item=>item.source_url).join('\n')+'\n'
   apiMock.post.mockReset().mockRejectedValueOnce(new Error('request failed'))

   await input.setValue(edited)
   await input.setValue(edited+link)
   expect(wrapper.vm.draft.imports).toEqual(previous)
   expect(wrapper.vm.draft.selected).toEqual(['a'])
   expect(wrapper.vm.draft.confirmed).toBe(true)
   expect(wrapper.findAll('.reference-card')).toHaveLength(3)
   expect(apiMock.post).not.toHaveBeenCalled()

   await wrapper.get('.clone-parse').trigger('click')
   await flushPromises()
   expect(wrapper.vm.draft.imports).toEqual(previous)
   expect(wrapper.vm.draft.selected).toEqual(['a'])

   const parsed={...previous[0]!,id:'new-import',source_url:link,assets:[{id:'new-image',url:'/new.png'} as Asset]}
   apiMock.post.mockResolvedValueOnce({data:[parsed]})
   await wrapper.get('.clone-parse').trigger('click')
   await flushPromises()
   expect(apiMock.post).toHaveBeenLastCalledWith('/clone/imports/bulk',{links:edited+link,entry,consent_version:'test-consent'})
   expect(wrapper.vm.draft.imports).toEqual([parsed])
   expect(wrapper.vm.draft.selected).toEqual(['new-image'])
   expect(wrapper.vm.draft.confirmed).toBe(false)
  } finally {wrapper.unmount()}
 })

 it.each(['single','batch'] as const)('only retries a failed link authorized by the server in %s',async(entry)=>{
  const wrapper=galleryHost(entry)
  try {
   const draft=wrapper.vm.draft
   const eligible={...draft.imports[0]!,status:'failed',can_retry_unbilled:true,assets:[]}
   const ineligible={...draft.imports[1]!,status:'failed',can_retry_unbilled:false,assets:[]}
   wrapper.vm.draft={...draft,imports:[eligible,ineligible]}
   apiMock.post.mockReset().mockResolvedValue({data:{...eligible,status:'queued',can_retry_unbilled:false}})
   await flushPromises()
   const controls=wrapper.findAll('[aria-label="重试解析"]')
   expect(controls).toHaveLength(1)
   expect(wrapper.findAll('.source-link-status p').map(row=>row.text())).toEqual([
    '解析失败，链接失效或者暂不支持该平台', '解析失败，链接失效或者暂不支持该平台',
   ])
   await controls[0]!.trigger('click')
   await flushPromises()
   expect(apiMock.post).toHaveBeenCalledExactlyOnceWith('/clone/imports/one/retry-unbilled')
   expect(wrapper.find('[aria-label="重试解析"]').exists()).toBe(false)
   expect(wrapper.vm.draft.imports.map(row=>row.status)).toEqual(['queued','failed'])
  } finally {wrapper.unmount()}
 })

 it.each(['single','batch'] as const)('separates zoom from selection and synchronizes duplicate contents in %s',async(entry)=>{
  const wrapper=galleryHost(entry)
  await wrapper.find('.reference-zoom').trigger('click')
  expect(wrapper.vm.draft.selected).toEqual(['a'])
  expect(wrapper.get('.test-modal h2').text()).toBe('图片预览')
  await wrapper.get('.modal-close').trigger('click')
  await wrapper.findAll('.reference-select')[2]!.trigger('click')
  expect(wrapper.vm.draft.selected).toEqual([])
  expect(wrapper.findAll('.reference-card.chosen')).toHaveLength(0)
  expect(wrapper.vm.draft.confirmed).toBe(false)
  wrapper.unmount()
 })
 it('stages selections and offers save, discard and continue editing on close',async()=>{
  const wrapper=galleryHost()
  await buttonWith(wrapper,'展开图库').trigger('click')
  await wrapper.get('.test-modal .reference-select').trigger('click')
  expect(wrapper.vm.draft.selected).toEqual(['a'])
  await buttonWith(wrapper,'取消').trigger('click')
  expect(wrapper.text()).toContain('参考图选择已更改，是否保存？')
  await buttonWith(wrapper,'继续编辑').trigger('click')
  expect(wrapper.findAll('.test-modal')).toHaveLength(1)
  await buttonWith(wrapper,'取消').trigger('click')
  await buttonWith(wrapper,'不保存').trigger('click')
  expect(wrapper.vm.draft.selected).toEqual(['a'])
  expect(wrapper.vm.draft.confirmed).toBe(true)
  await buttonWith(wrapper,'展开图库').trigger('click')
  await wrapper.get('.test-modal .reference-select').trigger('click')
  await buttonWith(wrapper,'取消').trigger('click')
  await buttonWith(wrapper,'保存并关闭').trigger('click')
  expect(wrapper.vm.draft.selected).toEqual([])
  expect(wrapper.vm.draft.confirmed).toBe(false)
  await buttonWith(wrapper,'展开图库').trigger('click')
  expect(wrapper.findAll('.test-modal .reference-card.chosen')).toHaveLength(0)
  await wrapper.findAll('.test-modal button').find(b=>b.text()==='全选')!.trigger('click')
  await buttonWith(wrapper,'保存选择').trigger('click')
  expect(wrapper.vm.draft.selected).toEqual(['a','b'])
  wrapper.unmount()
 })
 it.each(['single','batch'] as const)('shows only usable variant filters and images in %s',async(entry)=>{
  const wrapper=galleryHost(entry)
  try {
   const draft=wrapper.vm.draft
   const item=draft.imports[0]!
   wrapper.vm.draft={...draft,imports:[{
    ...item,site:'temu_uk',status:'partial_failed',error:'供应商报告了部分结果',
    warnings:[{code:'REGION_UNVERIFIED',message:'供应商未明确确认返回图库所属的国家站。'}],
    variant_options:['白色','黑色','无配图规格'],
    assets:[{...item.assets[0]!,variant_labels:['白色']},{...item.assets[1]!,variant_labels:['黑色']}],
   },{...draft.imports[1]!,variant_options:['无配图规格']} ]}
   await flushPromises()
   const inline=wrapper.get('.source-link-scroll')
   expect(inline.findAll('a').map(anchor=>anchor.text())).toEqual(['商品一','商品二'])
   expect(inline.findAll('select')).toHaveLength(1)
   expect(inline.findAll('option').map(option=>option.text())).toEqual(['全部图片','白色','黑色'])
   expect(inline.text()).not.toMatch(/供应商|部分商品图片|重试|重新解析|https?:/)
   expect(inline.find('.source-refresh').exists()).toBe(false)
   await inline.get('select').setValue('白色')
   expect(inline.findAll('.reference-card img').map(img=>img.attributes('src'))).toEqual(['/api/v1/clone/reference-preview/a','/api/v1/clone/reference-preview/duplicate'])
   await buttonWith(wrapper,'展开图库').trigger('click')
   const modal=wrapper.get('.test-modal')
   expect(modal.findAll('a').map(anchor=>anchor.attributes('href'))).toEqual(draft.imports.map(row=>row.source_url))
   expect(modal.findAll('select')).toHaveLength(1)
   await modal.get('select').setValue('黑色')
   expect(modal.findAll('.reference-card img').map(img=>img.attributes('src'))).toEqual(['/api/v1/clone/reference-preview/b','/api/v1/clone/reference-preview/duplicate'])
   expect(modal.text()).not.toMatch(/供应商|部分商品图片|重试|重新解析|https?:/)
  } finally {wrapper.unmount()}
 })
})
