// @vitest-environment jsdom
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import BatchHostingModal from './BatchHostingModal.vue'
import BatchTaskCard from './BatchTaskCard.vue'
import SuiteStructureConfig from './SuiteStructureConfig.vue'
import { createDefaultWorkspaceForm } from './workspace-model'
import type { BatchTaskDraft } from './batch-model'
import { createBatchJob } from '../../api/client'
import { message } from 'ant-design-vue'

vi.mock('../auth/auth-store', () => ({ useAuthStore: () => ({ isAuthenticated: true, isAdmin: true, showInsufficientBeans: () => false }) }))
vi.mock('./analytics', () => ({ trackWorkspaceEvent: vi.fn() }))
vi.mock('../../api/client', async (original) => ({
  ...await original<object>(),
  getWorkspaceConfig: vi.fn(async () => ({ max_upload_bytes: 1000, max_batch_tasks: 100, max_batch_item_assets: 6, max_active_batch_items: 1, max_provider_concurrency: 4 })),
  createBatchJob: vi.fn(async () => ({ id: 'batch' })),
}))

describe('batch suite modal', () => {
  it.each(['suite','aplus'] as const)('preserves one %s task and its batch settings on reopen', async businessType => {
    const wrapper = mount(BatchHostingModal, {
      props:{open:true,businessType,suiteForm:createDefaultWorkspaceForm()},
      global:{stubs:{'a-modal':defineComponent({template:'<div><slot name="title"/><slot/></div>'}),BatchHistoryDrawer:true}},
    })
    await flushPromises()
    const first=wrapper.findAllComponents(BatchTaskCard)[0]!
    first.vm.$emit('update',{...(first.props('task') as BatchTaskDraft),sellingPoints:'保留的商品内容'})
    wrapper.findAllComponents(BatchTaskCard)[1]!.vm.$emit('delete')
    await flushPromises()
    const language=wrapper.findAll<HTMLSelectElement>('.batch-global-grid select')[2]!
    const value=language.element.options[language.element.options.length-1]!.value
    await language.setValue(value)
    const taskId=(wrapper.findComponent(BatchTaskCard).props('task') as BatchTaskDraft).id
    const globalBefore=JSON.stringify(wrapper.findComponent(BatchTaskCard).props('globalParams'))
    await wrapper.setProps({open:false})
    await wrapper.setProps({open:true,suiteForm:{...createDefaultWorkspaceForm(),language:'中文'}})
    await flushPromises()
    expect(wrapper.findAllComponents(BatchTaskCard)).toHaveLength(1)
    expect(wrapper.findComponent(BatchTaskCard).props('task')).toMatchObject({id:taskId,sellingPoints:'保留的商品内容'})
    expect(JSON.stringify(wrapper.findComponent(BatchTaskCard).props('globalParams'))).toBe(globalBefore)
    wrapper.unmount()
  })
  it('submits 100 configured products and prevents a 101st card', async () => {
    const form = createDefaultWorkspaceForm()
    form.mode = 'custom'
    form.customCounts = { white_background: 1, scene: 0, selling_point: 0, other: 0 }
    const wrapper = mount(BatchHostingModal, {
      props: { open: true, businessType: 'suite', suiteForm: form },
      global: { stubs: {
        'a-modal': defineComponent({ template: '<div><slot /></div>' }),
        BatchHistoryDrawer: true,
      } },
    })
    await flushPromises()
    const first = wrapper.findAllComponents(BatchTaskCard)[0]!
    first.vm.$emit('update', { ...(first.props('task') as BatchTaskDraft), sellingPoints: 'Durable', assets: [{ id: 'asset', url: '/demo.png', original_name: 'demo' }] })
    await flushPromises()
    wrapper.findAllComponents(BatchTaskCard)[1]!.vm.$emit('delete')
    await flushPromises()
    for (let i = 1; i < 100; i++) {
      wrapper.findComponent(BatchTaskCard).vm.$emit('copy')
      await flushPromises()
    }
    expect(wrapper.findAllComponents(BatchTaskCard)).toHaveLength(100)
    expect(wrapper.text()).not.toContain('提交后后台排队生成')
    const warning = vi.spyOn(message, 'warning')
    await wrapper.find('.batch-add-task').trigger('click')
    expect(warning).toHaveBeenCalledWith('单批最多 100 个商品任务')
    wrapper.findComponent(BatchTaskCard).vm.$emit('copy')
    await flushPromises()
    expect(warning).toHaveBeenCalledTimes(2)
    expect(wrapper.findAllComponents(BatchTaskCard)).toHaveLength(100)
    const globalStructure = wrapper.findComponent(SuiteStructureConfig)
    expect(globalStructure.props('params')).toMatchObject({ mode: 'custom', count: 1 })
    // Changing unrelated global fields must retain the structure.
    await wrapper.find('.batch-global-grid select').setValue('亚马逊')
    expect(globalStructure.props('params')).toMatchObject({ mode: 'custom', count: 1 })
    await wrapper.find('.submit-batch-action').trigger('click')
    await flushPromises()
    const payload = vi.mocked(createBatchJob).mock.calls.at(-1)![0]
    expect(payload.items).toHaveLength(100)
    expect(payload.global_params).toMatchObject({ mode: 'custom', count: 1, custom_counts: form.customCounts })
    expect(wrapper.text()).toContain('预计生成 100 张')
    wrapper.unmount()
  }, 30000)
})
