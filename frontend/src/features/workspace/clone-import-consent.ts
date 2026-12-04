import { defineComponent, h, ref } from 'vue'
import { Modal, Checkbox } from 'ant-design-vue'
import { api } from '../../api/client'

export async function confirmCloneImport(): Promise<string | null> {
  const { data } = await api.get<{version:string;remember:boolean}>('/clone/import-consent')
  if (data.remember) return data.version
  return new Promise(resolve => {
    const agreed = ref(false)
    const remember = ref(false)
    const dialog = Modal.confirm({
      title: '参考链接使用说明',
      centered: true,
      width: 480,
      okText: '确认解析',
      cancelText: '取消',
      okButtonProps: { disabled: true },
      content: h(defineComponent({ setup: () => () => h('div', { class: 'clone-import-notice' }, [
        h('p', '请确认你有权将链接中的图片用于 AI 创作，并遵守来源平台规则。生成内容用于商业用途前，请自行核查权利与合规风险。'),
        h('div', { style: 'margin-top:20px' }, h(Checkbox, {
          checked: agreed.value,
          'onUpdate:checked': (value:boolean) => { agreed.value=value; dialog.update({okButtonProps:{disabled:!value}}) }
        }, () => '我已阅读并同意')),
        h('div', { style: 'margin-top:12px' }, h(Checkbox, {
          checked: remember.value, 'onUpdate:checked': (value:boolean) => { remember.value=value }
        }, () => '以后不再提示'))
      ]) })),
      async onOk() {
        if (!agreed.value) return Promise.reject()
        await api.put('/clone/import-consent', {version:data.version,remember:remember.value})
        resolve(data.version)
      },
      onCancel() { resolve(null) }
    })
  })
}
