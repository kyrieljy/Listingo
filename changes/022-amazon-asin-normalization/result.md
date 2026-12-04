# 本地交付记录（2026-12-01）

## 结果

- HTTP404/410统一提示“该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。”，不再断言商品已下架。
- ASIN不同时，要求美国站规范商品链接、商品表单编号、当前商品图库一致。满足条件直接解析当前商品；记录映射依据并提示用户核对，不增加确认弹窗、不自动生图。缺失、冲突、仿冒域名和其他国家站继续拦截。
- 返回可选resolved_url、warnings，原source_url保留。警告与映射关系保存在现有metadata_json中，无新增数据库迁移。后台详情同时展示请求与当前商品编号。
- 首页、托管共用提示；已保存草稿和旧记录兼容。用户确认保留的低分辨率原图显示提示及逐图标记。

## 验证

| 检查 | 结果 |
|---|---|
| 后端隔离回归 | `.venv/Scripts/python.exe -m pytest backend/unit_tests -q`：111 passed |
| 前端回归 | `cd frontend; npm run test:run`：122 passed，14个文件 |
| TypeScript与构建 | `cd frontend; npm run build`：通过；保留既有大资源包提示 |
| 新增后端场景 | 保存的真实页面、合法映射、缺失规范链接、规范/表单冲突、其他SKU、其他国家站、仿冒/非法规范地址、缺少当前图库、原编号不变、HTTP跳转、浏览器回退、旧接口默认值、低清保留和小图过滤 |
| 额度验证 | NOT_FOUND不创建GenerationJob，BeanGrant余额、BeanLedger及QuotaLedger均无变化 |
| 前端场景 | 首页/托管展示映射提示、低分辨率标记及两张可选图；刷新恢复；旧记录无新增字段可展示；不额外确认、不自动发生成请求 |
| 页面交互 | Windows Edge，1440×1000和390×844；实际Vue组件、模拟解析API；首页→刷新→打开托管→移动端生成参数，提示存在且无运行时错误、空白或Vite错误覆盖层 |
| 工作树检查 | `git diff --check`通过；未暂存或提交 |

前端页面检查沿用frontend-testing-debugging流程。Browser plugin not available，使用Playwright/Edge。临时脚本与截图位于 `C:/Users/54901/AppData/Local/Temp/listingo-normalization-qa*`；这是组件测试入口，不是生产数据库端到端测试。

回归发现上一轮移动端导航测试仍断言旧的直接子按钮选择器；已更新为实际存在的admin-nav-menu按钮选择器，保持此前修复的移动端图标导航行为。

## 第五个真实链接

输入 `https://www.amazon.com/dp/B00PIZ8FOA`，保存页面的规范链接与表单ASIN均为 `B072MPKF5X`。真实图库literal投影为1991字节测试样本，只保留商品标题、规范链接、表单编号与图库，不保存会话或遥测。

除固定样本测试外，另用此前保存的完整公开页面进入真实导入流程，实际下载两张CDN图片并写入隔离资产存储：

| 图片 | 实际尺寸 | 结果 |
|---|---|---|
| 主图 | 950×1474 | 保留 |
| 副图 | 350×235 | 按用户补充确认保留，返回LOW_RESOLUTION提示及对应asset_id |

任务状态succeeded，包含ASIN_NORMALIZED和LOW_RESOLUTION两条提示，不计入ASIN冲突失败。报告位于忽略目录 `data/exports/amazon-normalization/replay-live-images-final/report.json`。本次是“保存页面回放＋真实CDN下载”，不冒充新鲜商品页联网成功。

用户确认后采用的尺寸边界：256×256及以上维持原规则；已识别initial图库的原图短边至少100、长边至少256、面积至少60,000像素时也保留并提示低清；更小图片、仅DOM回退取得的低清图片继续过滤。

## 新鲜页面复测及限制

本轮对第五个商品链接只做一次新鲜页面复测。站点返回访问验证，程序识别为VERIFICATION_REQUIRED并停止，没有浏览器回退或重试绕过，没有调用生图模型。记录在 `data/exports/amazon-normalization/live/report.json`。

编号映射逻辑、真实图片下载和前端提示已经验证；当前网络环境的新鲜页面访问仍受亚马逊验证限制。本变更不解决站点风控，不宣称完整实时联网链路已通过。

所有改动保留本地。未执行Git暂存、提交、推送，未发布、修改生产或执行生产迁移。
