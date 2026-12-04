// @vitest-environment jsdom
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Modal } from 'ant-design-vue'
import { createBatchJob, type Asset } from '../../api/client'
import CloneBatchHostingModal from './CloneBatchHostingModal.vue'
import { newCloneDraft } from './clone-draft'
import { cloneDefaults } from './clone-model'

vi.mock('../auth/auth-store', () => ({ useAuthStore: () => ({
  user: { id: 'requirements-test' }, isAuthenticated: true, canUseBatchGeneration: true,
}) }))
vi.mock('ant-design-vue', () => ({
  Modal: { confirm: vi.fn() }, message: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
}))
vi.mock('../../api/client', async original => ({
  ...await original<object>(),
  api: { post: vi.fn(async () => ({})) },
  createBatchJob: vi.fn(async () => ({ id: 'batch' })),
}))

const storageKey = 'listingo-clone-batch-requirements-test'
async function openModal() {
  const task = newCloneDraft()
  task.imports = [{ id: 'import', status: 'succeeded', source_url: 'https://example.com/product', title: '商品', assets: [{ id: 'reference', url: '/reference.png' } as Asset], error: null, error_code: null }]
  task.selected = ['reference']
  task.overridesOpen = true
  const wrapper = mount(CloneBatchHostingModal, {
    props: { open: false, initialSettings: { ...cloneDefaults(), extra_requirements: '全局要求' } },
    global: { stubs: {
      'a-modal': defineComponent({ template: '<div><slot name="title" /><slot /></div>' }),
      CloneSourceEditor: true, BatchHistoryDrawer: true,
    } },
  })
  await wrapper.setProps({ open: true })
  await flushPromises()
  wrapper.findComponent({name:'CloneSourceEditor'}).vm.$emit('update:modelValue',task)
  await flushPromises()
  return wrapper
}

describe('clone task requirement inheritance', () => {
  beforeEach(() => { localStorage.clear(); vi.clearAllMocks() })

  it.each([
    ['单独要求', '单独要求'],
    ['', '更新后的全局要求'],
    [' \n ', '更新后的全局要求'],
  ])('submits the effective requirements after input %j', async (input, expected) => {
    const wrapper = await openModal()
    const field = wrapper.get('.clone-task-card textarea')
    expect(field.attributes('disabled')).toBeUndefined()
    expect(field.attributes('placeholder')).toBe('默认跟随全局要求')
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    await field.setValue('先填写独立要求')
    await field.setValue(input)
    await wrapper.get('.batch-global-panel textarea').setValue('更新后的全局要求')
    await wrapper.get('.clone-task-card .primary-action').trigger('click')
    await wrapper.get('.submit-batch-action').trigger('click')
    await vi.mocked(Modal.confirm).mock.calls.at(-1)![0].onOk?.()
    expect(vi.mocked(createBatchJob).mock.calls.at(-1)![0]).toMatchObject({ items: [{ overrides: { extra_requirements: expected } }] })
    wrapper.unmount()
  })

  it('ignores and removes no current task from a legacy stored draft', async () => {
    localStorage.setItem(storageKey, JSON.stringify({tasks:[{name:'旧草稿'}]}))
    const wrapper = await openModal()
    expect(wrapper.text()).not.toContain('旧草稿')
    expect(wrapper.get('.submit-batch-action').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })
  it('keeps a single task and edited global settings when the modal reopens', async () => {
    const wrapper = await openModal()
    await wrapper.get('.batch-global-panel textarea').setValue('本次托管设置')
    await wrapper.get('.clone-task-card textarea').setValue('本任务要求')
    const id = wrapper.findComponent({name:'CloneSourceEditor'}).props('modelValue').id
    await wrapper.setProps({open:false})
    await wrapper.setProps({initialSettings:{...cloneDefaults(),extra_requirements:'主页面已改变'},open:true})
    expect(wrapper.findComponent({name:'CloneSourceEditor'}).props('modelValue').id).toBe(id)
    expect(wrapper.get<HTMLTextAreaElement>('.batch-global-panel textarea').element.value).toBe('本次托管设置')
    expect(wrapper.get<HTMLTextAreaElement>('.clone-task-card textarea').element.value).toBe('本任务要求')
    expect(localStorage.getItem(storageKey)).toBeNull()
    wrapper.unmount()
  })
  it('clears task rows without clearing global batch settings', async () => {
    const wrapper = await openModal()
    await wrapper.get('.batch-global-panel textarea').setValue('保留全局设置')
    await wrapper.get('.batch-modal-toolbar button').trigger('click')
    expect(wrapper.get<HTMLTextAreaElement>('.batch-global-panel textarea').element.value).toBe('保留全局设置')
    expect(wrapper.findComponent({name:'CloneSourceEditor'}).props('modelValue').selected).toEqual([])
    wrapper.unmount()
  })

})
