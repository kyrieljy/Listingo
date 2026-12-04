# 本地交付与验收记录（2026-12-01）

## 范围

按最新需求，仅收集 amazon.com 当前 ASIN 的套图主图、副图。不提取详情页、A+图片，不滚动加载这些区域。模板与生图流程的其他规则保持现有实现。

新增独立适配器、站点开关及版本选择、管理员诊断、同逻辑请求重试历史、阶段耗时与图片来源记录、运维指标及运营漏斗。其他站点未开放。后台入口 `/admin/link-parsers`；运维和运营页面复用解析指标组件。

## 本地自动化验证

| 检查 | 结果与边界 |
|---|---|
| `.venv/Scripts/python.exe -m pytest backend/unit_tests -q` | 84 passed。临时 SQLite、模拟网络；含30个合成图库结构用例，明确不等于30个真实商品。 |
| `cd frontend; npm run test:run` | 14个文件、119项通过。 |
| `cd frontend; npm run build` | TypeScript和构建通过；仍有原有大资源包提示。 |
| `.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head --sql` | PostgreSQL离线SQL生成通过，未执行数据库迁移。 |
| `git diff --check` | 通过；只读检查，未暂存或提交。 |
| 桌面/移动端浏览器 | Windows Edge，1440×1000和390×844；模拟 API 数据。配置保存、诊断打开详情、关闭及同ID重试通过，无页面运行时错误、空白或Vite错误覆盖层。修正移动端导航文字挤压。 |

Browser plugin not available，因此浏览器检查使用本机 Playwright + Edge。临时脚本及截图位于 `C:/Users/54901/AppData/Local/Temp/listingo-parser-qa*`，未纳入源码。页面QA不等于真实数据库端到端验收。

覆盖当前图库顺序、高清优选、JSON/parseJSON/JSON.parse字符串安全解码；A+、详情、视频、推荐和不同ASIN排除；网络范围和跳转边界；限流与失效错误；重试分母去重、管理员及探测流量排除、告警与质量门槛。已有复刻链路回归包含0～3张商品图、四张有序模型输入、100个商品任务及失败项重试。

## 真实联网冒烟

样本：`https://www.amazon.com/dp/B09VFHTBT7`。完整运行公开页面抓取、图库抽取、实际下载验证和临时资产存储；此次取得6张有效图库图片，耗时14.94秒，状态succeeded。此前通用抽取曾退化为1张。此次未调用生图模型，未使用生产数据库。

已查看6张下载图片的合并预览，内容为商品主图与卖点辅图；其中原图库自带尺寸/颜色对比画面。它们是当前图库里的图片，不是从其他SKU或详情容器另外收集的图片。尚未完成独立人工完整性标注，样本保留 `human_reviewed: false`，不自动计算通过的准确率、召回率。

原始结果、来源元数据、下载图片及验收汇总保留在本地忽略目录 `data/exports/amazon-us-gallery-live/`。`report.json` 为真实运行记录，`acceptance.json` 明确返回“未验收”。

## 后续真实测试流程

1. 补齐30个允许测试的真实美国站商品，至少5类，人工记录当前ASIN、主副图库顺序、预期图片identity及禁止混入图片。页面结构样本和下载图片须有可使用依据。
2. 用人工标注的真实固定样本回归适配器，任何跨商品混图均不放行。合成用例不能替代该步骤。
3. 在生产同类Linux/捆绑Chromium中运行每个样本至少3轮，覆盖两个上海时区日期；每轮保存单独输出目录。验证/限流照实计失败，不替换失败商品抬高指标。
4. 复核CDN变化、下载结果和图片顺序，再以 `scripts/amazon_acceptance.py` 汇总各轮报告与真实固定回归结果。其 `quality_upload` 对象可供管理员导入。Linux环境和逐样本跨日覆盖未满足时，即使数量够也不放行。
5. 验收要求至少90次中86次可用、主图库召回100%、准确率至少99%、零混入其他商品、P95不超过60秒。没有详情/A+召回指标。

运行示例（仅本地测试环境）：

```powershell
.venv/Scripts/python.exe scripts/clone_parser_smoke.py --cases changes/021-amazon-us-gallery/amazon-cases.json --output data/exports/amazon-gallery-round-1
.venv/Scripts/python.exe scripts/amazon_acceptance.py --manifest changes/021-amazon-us-gallery/amazon-cases.json --reports data/exports/amazon-gallery-round-1/report.json data/exports/amazon-gallery-round-2/report.json data/exports/amazon-gallery-round-3/report.json --golden-report data/exports/amazon-gallery-golden.json --output data/exports/amazon-gallery-acceptance.json
```

## 未完成验收条件

当前只有1个真实样本、1轮Windows/Edge测试；30个真实人工标注样本、Linux/捆绑Chromium跨日90次、PostgreSQL真实迁移及完整系统联调均未完成。当前后台“未验收”是有意保留的状态。解析并发限制目前在应用进程内；多实例全局配额仍需部署形态联调。

所有更改仅保留本地；未执行Git暂存、提交或推送，未发布或修改生产，未执行生产迁移。
