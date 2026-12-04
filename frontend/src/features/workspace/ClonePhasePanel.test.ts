// @vitest-environment jsdom
import { reactive } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ClonePhasePanel from './ClonePhasePanel.vue'

const mocks=vi.hoisted(()=>({auth:{user:null as null|{id:string},beanSummary:null,isAuthenticated:false,canUseBatchGeneration:false,canExportWithoutWatermark:false,acknowledgeWatermark:async()=>false},get:vi.fn()}))
const auth=reactive(mocks.auth)
vi.mock('../auth/auth-store',()=>({useAuthStore:()=>auth}))
vi.mock('../../api/client',()=>({api:{get:mocks.get,post:vi.fn()},generationDownloadUrl:()=>'/download',batchSelectionDownloadUrl:()=>'/batch-download',isInsufficientBeansError:()=>false}))
const mountPanel=()=>mount(ClonePhasePanel,{global:{stubs:{CloneSourceEditor:true,CloneBatchHostingModal:true,ModelPreferencePicker:true,'a-modal':true,'a-drawer':true,'a-tooltip':true}}})

describe('clone welcome and result switching',()=>{
 beforeEach(()=>{localStorage.clear();auth.user=null;auth.isAuthenticated=false;mocks.get.mockReset()})
 it('shows the static demonstration without requesting generation or adding references',async()=>{
  const wrapper=mountPanel();await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(true)
  expect(wrapper.get('.workspace-generate-button').attributes('disabled')).toBeDefined()
  expect(mocks.get).not.toHaveBeenCalled()
  wrapper.unmount()
 })
 it('restores a server-side active result and returns to the demonstration for a new task',async()=>{
  auth.user={id:'qa'};auth.isAuthenticated=true
  localStorage.setItem('listingo-clone-qa',JSON.stringify({jobId:'saved-job'}))
  mocks.get.mockResolvedValue({data:[{id:'saved-job',status:'running',progress:50,count:1,created_at:'2026-12-01T00:00:00Z',params:{reference_assets:[{id:'reference',url:'/reference.png'}]},items:[{id:'result',index:1,status:'succeeded',versions:[{id:'version',url:'/generated.png'}]}]}]})
  const wrapper=mountPanel();await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(false)
  expect(wrapper.get('img[alt="第 1 张生成结果"]').attributes('src')).toBe('/generated.png')
  expect(wrapper.find('.clone-compare').exists()).toBe(false)
  expect(wrapper.find('.result-card.selected').exists()).toBe(true)
  await wrapper.get('button[aria-label="预览"]').trigger('click')
  expect(wrapper.emitted('result-action')?.[0]).toEqual(['preview',expect.objectContaining({id:'result'})])
  await wrapper.get('button[aria-label="选择第 1 张"]').trigger('click')
  expect(wrapper.find('.result-card.selected').exists()).toBe(false)
  ;(wrapper.vm as unknown as {startNewTask:()=>void}).startNewTask();await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(true)
  expect(wrapper.find('img[alt="第 1 张生成结果"]').exists()).toBe(false)
  wrapper.unmount()
 })
 it('ignores legacy browser inputs and keeps default generation settings visible',async()=>{
  auth.user={id:'qa'};auth.isAuthenticated=true
  localStorage.setItem('listingo-clone-qa',JSON.stringify({form:{selling_points:'真空保温',extra_requirements:'保留背景'}}))
  mocks.get.mockResolvedValue({data:[]})
  const wrapper=mountPanel();await flushPromises()
  expect(wrapper.find('.clone-generation-settings .section-title button').exists()).toBe(false)
  expect(wrapper.get('.clone-generation-settings select[aria-label="图片语言"]').isVisible()).toBe(true)
  expect(wrapper.findAll('.clone-copy-section textarea')).toHaveLength(1)
  expect(wrapper.get<HTMLTextAreaElement>('textarea[aria-label="统一复刻要求（选填）"]').element.value).toBe('')
  expect(wrapper.find('.clone-copy-section .section-title em').exists()).toBe(false)
  wrapper.unmount()
 })
})

describe('clone draft and active-task lifecycle', () => {
 beforeEach(()=>{localStorage.clear();auth.user={id:'qa'};auth.isAuthenticated=true;mocks.get.mockReset()})
 const activeJob={id:'active-job',status:'running',progress:50,count:1,created_at:'2026-12-01T00:00:00Z',params:{},items:[{id:'result',index:1,status:'succeeded',versions:[{id:'v',url:'/generated.png'}]}]}
 it('does not reopen a completed result or draft from browser storage',async()=>{
  localStorage.setItem('listingo-clone-qa',JSON.stringify({jobId:'completed',form:{extra_requirements:'旧要求'},draft:{links:'旧链接'}}))
  mocks.get.mockResolvedValue({data:[{...activeJob,id:'completed',status:'succeeded'}]})
  const wrapper=mountPanel();await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(true)
  expect(wrapper.get<HTMLTextAreaElement>('.clone-copy-section textarea').element.value).toBe('')
  expect(localStorage.getItem('listingo-clone-qa')).toContain('旧要求')
  wrapper.unmount()
 })
 it('selects the latest server active task, ignoring newer completed tasks',async()=>{
  mocks.get.mockResolvedValue({data:[{...activeJob,id:'old',created_at:'2026-11-01T00:00:00Z'},{...activeJob,id:'completed',status:'succeeded',created_at:'2026-12-03T00:00:00Z'},activeJob]})
  const wrapper=mountPanel();await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(false)
  expect(wrapper.findComponent({name:'CloneResultWorkspace'}).props('jobs')[0].id).toBe('active-job')
  wrapper.unmount()
 })
 it('ignores an active-task lookup that returns after starting a new task',async()=>{
  let resolve!: (value:unknown)=>void
  mocks.get.mockReturnValue(new Promise(done=>{resolve=done}))
  const wrapper=mountPanel()
  ;(wrapper.vm as unknown as {startNewTask:()=>void}).startNewTask()
  resolve({data:[activeJob]});await flushPromises()
  expect(wrapper.find('.clone-showcase').exists()).toBe(true)
  wrapper.unmount()
 })
 it('clears inputs on account change and rejects the old account response',async()=>{
  let resolve!: (value:unknown)=>void
  mocks.get.mockReturnValueOnce(new Promise(done=>{resolve=done})).mockResolvedValue({data:[]})
  const wrapper=mountPanel()
  await wrapper.get('.clone-copy-section textarea').setValue('账号A要求')
  auth.user={id:'second'};await flushPromises()
  resolve({data:[activeJob]});await flushPromises()
  expect(wrapper.get<HTMLTextAreaElement>('.clone-copy-section textarea').element.value).toBe('')
  expect(wrapper.find('.clone-showcase').exists()).toBe(true)
  wrapper.unmount()
 })
})
