# 真实图片解析稳定性验证（2026-12-01补测）

此前只测1个真实商品，验证明显不足。本轮已经执行真实公开页面抓取、图库提取、图片下载、尺寸检查和隔离资产存储，不再以单元测试代替联网结果。

## 实际结果

| 指标 | 结果 |
|---|---|
| 输入链接 | 35个固定真实美国站链接，覆盖8类 |
| 重复次数 | 每个链接3次，共105次请求 |
| 得到图库 | 90次，来自30个商品；这30个商品均3/3成功 |
| 下载合格图片 | 789张，单商品每轮6～16张 |
| 同商品三轮图库 | 30个有图商品的图片identity和顺序均一致 |
| 全部输入可用率 | 90/105＝85.71%，包含所有失效/不一致链接，没有剔除失败 |
| P95总处理耗时 | 24.8秒（不含测试脚本排队） |
| 图片范围 | 当前商品图库主、副图；未从详情/A+容器采集 |
| 运行环境 | Windows、Python生产解析链路；备用浏览器为Edge，实际有图样本均静态抽取，无浏览器回退 |
| 生图调用/生产数据库 | 均为0；测试数据库与文件存储隔离 |

最初固定30条；随后额外固定5条扩大有效商品覆盖，原30条及其所有失败均保留。不是用成功样本替换失败样本后宣称105/105成功。

## 全部失败及原因

| ASIN | 三轮结果 | 判定 |
|---|---|---|
| B00B7GV8O2 | 3次NOT_FOUND | 亚马逊HTTP 404，无可下载商品页 |
| B07M5SXDZM | 3次NOT_FOUND | 亚马逊HTTP 404 |
| B07GZWQ2YZ | 3次NOT_FOUND | 亚马逊HTTP 404 |
| B07JJC8NWP | 3次NOT_FOUND | 亚马逊HTTP 404 |
| B00PIZ8FOA | 3次ASIN_MISMATCH | 请求ASIN与页面隐藏ASIN/规范链接B072MPKF5X不一致，保守拦截，不擅自采用另一个商品/包装 |

失败不创建生图任务，不调用模型。上述ASIN不一致情况应由用户改用页面当前商品链接，不能为提高可用率去掉商品一致性检查。以上是当前测试出口的HTTP结果，不以404直接断言商品已在所有地区下架。

## 图片核对的实际深度

- 已逐组查看30个有图商品首轮全部263张下载图的预览，内容与商品标题、图库相符；没有发现额外采集的评价图、推荐模块、详情/A+图。
- 一些卖家自己的辅图包含多色、尺寸比较及搭配商品。保留这类原图库图片；“不抓其他SKU”指不另外合并其他SKU图库，不承诺删除原辅图中的其他颜色或商品画面。
- 11个商品重复下载时有文件SHA变化，图库identity、顺序和尺寸不变。首两轮32对变化文件做了像素差异测量和并排预览，画面内容一致，差别与编码/细微像素变化相符；未据此自动标成“正式准确率通过”。
- 尝试用页面BTF变体数据做第二数据源核对，发现该数据通常仅含每个变体的一张主图，不能用它宣称整套图库100%召回。未将这项探索计为通过的完整性验收。
- 以上为Codex图像检查和重复一致性验证，不冒充独立人工标注集。不报告未经独立标注的100%图库准确率/召回率。

## 可自动复跑的流程

1. 输入样本固定在 `live-cases-35.json`，保留全部35条。
2. 每轮实际运行公开抓取和下载，输出到独立目录，记录每条ASIN、图片、尺寸、哈希、耗时、错误以及原始公开页面，便于复现；不带登录凭据、不绕过验证码。
3. 通过 `amazon_stability.py` 汇总所有轮次。重复导入同一轮不会增加次数；所有失败仍在分母，图片顺序变化和CDN哈希变化单独列出。

```powershell
.venv/Scripts/python.exe scripts/clone_parser_smoke.py --cases changes/021-amazon-us-gallery/live-cases-35.json --output data/exports/amazon-stability-next/round-1 --browser-channel msedge
# 同样运行 round-2、round-3，输出目录不得相同
.venv/Scripts/python.exe scripts/amazon_stability.py --manifest changes/021-amazon-us-gallery/live-cases-35.json --reports data/exports/amazon-stability-next/round-1/report.json data/exports/amazon-stability-next/round-2/report.json data/exports/amazon-stability-next/round-3/report.json --output data/exports/amazon-stability-next/summary.json
```

`clone_parser_smoke.py` 没有独立人工oracle时会返回非零的“未正式验收”退出码，即使已下载图片。应检查报告的status/image_count；`acceptance_passed`与“能拿到图片”不是同一个概念。Linux正常环境省略 `--browser-channel`，使用已安装的捆绑Chromium。

本次报告位于忽略目录 `data/exports/amazon-stability/summary.json`。首两轮原30条分别在 `round-1/round-2`，额外5条在 `extra-round-1/extra-round-2`，第三轮全部35条在 `round-3`。每条链接恰好3次，合计105次。

## 当前结论与边界

本机实测中，30个可公开读取且ASIN一致的商品均连续3次成功拿到主副图，重复图库一致；未发现需要通过更改解析规则才能修复的这类商品漏图失败。当前失败来自404及ASIN变更，均明确报错。

这提供了真实、重复的“拿到图片”证据。它没有把全输入可用率85.71%改写成100%，也不等同于“任意亚马逊链接、任意网络环境都稳定”。先前包含失效商品的95%总可用率正式门槛仍未达到；跨日、Linux实际网络和独立人工召回率验收也不能用本轮同日Windows结果替代。后续环境验证在上线前进行，不应再成为停止本地真实测试的理由。

新增汇总脚本的分母、失败保留、CDN变更和重复报告防重已加入单元测试；后端共87项通过。本轮未改动前端，沿用上一轮119项前端及构建通过的结果。

未暂存、提交或推送Git，未发布、修改生产或执行生产迁移。
