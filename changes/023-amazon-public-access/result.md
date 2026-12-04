# 公开访问解析完善：本地交付与验证

日期：2026-12-01（上海时间）。本轮只改本地工作区，未暂存、提交、推送 Git，未访问或修改生产，未调用生图模型。

## 已落地改动

1. 区分普通 Continue shopping、验证码和登录。普通无挑战 GET 表单最多点击一次；点击后落到首页可返回原商品一次；重复确认、真实验证码、登录均停止。
2. 浏览器使用自己的请求头和匿名 Cookie，通过受校验的公网 IP 传输；每个主文档跳转重新进入安全校验，修复跳转漏拦截、Cookie丢失和按固定IP串Cookie风险。
3. 修复 Amazon 渲染页面根节点 `a-video` 特性标记误伤整页、导致有图库却抽不到图的问题。
4. 主文档已有图库时立即提取，跳过无关脚本／媒体；不足时只动态重载一次。关闭浏览器时等待路由回调结束，消除已观察到的 TargetClosed 未处理异常。
5. 图片按3个并发下载，仍按原图库顺序保存与去重。排队等待从60秒有效处理预算中分离，避免浏览器排队吞掉下载时间。
6. 增加按用户隔离的短期匿名会话、原始时间锚定的10分钟成功缓存、同商品并发合并、页面入口节流及访问受限后的5分钟冷却。缓存命中不刷新TTL，也不跨用户复用资产。
7. 运维单列缓存命中、有效处理／排队／总耗时P95；保留首次与最终逻辑请求统计、失败分类、部分解析和诊断数据。
8. 保留前一轮404/410提示、受约束的ASIN映射、350×235原图保留及低清提醒。范围始终为主、副图库，排除详情／A+。

全部条件及用户可见行为见 [rules.md](rules.md)。

## 自动化验证

| 验证 | 实际结果 |
|---|---|
| 后端隔离回归 | 最终132 passed；包含FastAPI接口、任务执行、权限、归属、缓存、预算、失败重试及监控分母测试 |
| 监控耗时补充断言 | 34 passed；独立校验处理、排队、总耗时不能混为同一指标 |
| 前端 | 122 passed，14个测试文件；TypeScript及Vite构建通过 |
| 原生Edge验证状态机 | 13/13 passed，模拟HTTP响应＋真实浏览器导航／点击，未向真实站点提交验证码或登录信息 |
| 工作区空白检查 | git diff --check通过 |

浏览器13例：单次普通确认、确认后回首页、重复确认、验证码、登录、外站跳转、确认后外站跳转、同站安全跳转、短链Cookie隔离、循环跳转限制、匿名会话复用、动态重载、已有图库时阻断无关资源并正确收尾。

命令：

```powershell
.venv/Scripts/python.exe -m pytest backend/unit_tests -q
.venv/Scripts/python.exe scripts/amazon_browser_confirmation_check.py --browser-channel msedge --output data/exports/amazon-access-feasibility/confirmation-final.json
cd frontend
npm run test:run
npm run build
```

## 真实联网重复测试

使用固定35链接、8类商品清单，缓存关闭。每轮执行实际导入业务、实际下载CDN图片并保存到隔离存储，测试数据库为临时SQLite；不接生产数据库。脚本保存原始／浏览器页面、图片、错误、ASIN归属、顺序、文件哈希及源代码指纹。没有人工标注oracle时命令退出2并标 `EXTRACTED_UNREVIEWED`，不代表没拿到图，也不冒充质量验收通过。

最终代码指纹为 `d784e9516964d9d91140c42345d4e84c3820831c303cd30cf768f9a881e0ead5`；三轮、独立重试及缓存检查使用同一份解析实现。原始证据目录：`data/exports/amazon-access-delivery/`，三轮完成时间为上海时间14:28、14:32、14:37左右。

| 固定35链接 | 完整成功 | 部分解析 | 无图片失败 | 实际下载图片 |
|---|---:|---:|---:|---:|
| 第1轮 | 31 | 0 | 4（404） | 267 |
| 第2轮 | 31 | 0 | 4（404） | 267 |
| 第3轮 | 30 | 1（下载超时） | 4（404） | 264 |
| 合计105次 | 92 | 1 | 12 | 798 |

- 所有输入可用率为93/105＝88.57%，完整成功率92/105＝87.62%。没有删除404分母，不能宣称整批达到95%最终可用率门槛。
- 31个本次可访问商品均在三轮拿到图片（93/93）；其中92/93完整结束，1次为部分结果。此子集成绩单列，不替代总成功率。
- 总耗时P95为36.64秒，处理P95为36.563秒，排队P95为3.029秒；每项独立统计，不能相加不同分位数当总P95。
- 三轮零缓存命中；无验证码、登录、限流、403、结构识别或ASIN冲突失败。首次两轮地址顺序和文件哈希全部相同。
- 30个商品三轮完整输出且图库地址顺序一致；余下1个因第三轮只下载5/8张而不满足完整重复性。
- 第三轮7个商品共16张文件哈希变化，但图库地址、实际尺寸与顺序一致。离线解码比较的平均像素差为0.0058～2.187/255，逐对截图检查未见主体或文案改变，可能是CDN编码差异；不能据此断言字节或像素完全相同。对照保存为 `cdn-review.html/png/json`。这是本次检查，非独立人工标注验收。
- B01MY5MZSQ第三轮：识别8张、保存5张，在60秒有效预算处停止；独立关闭缓存重试取得8/8，耗时57.58秒、处理57.469秒，顺序与第一轮相同。原第三轮部分失败保留，重试不纳入105次成绩。证据：`download-retry/report.json`。
- 第五个链接三轮均成功映射B00PIZ8FOA→B072MPKF5X，保留950×1474、350×235两张，返回ASIN_NORMALIZED和LOW_RESOLUTION提示。
- 单独缓存测试：同用户同商品3次，1次真实页面＋2次图片下载、2次缓存命中，3次均返回2张；原始抓取时间不续期。见 `cache-check/report.json`，不纳入真实联网稳定性。
- 三轮stderr日志均为空，没有之前的TargetClosed未处理异常。

```powershell
.venv/Scripts/python.exe scripts/clone_parser_smoke.py --cases changes/021-amazon-us-gallery/live-cases-35.json --output data/exports/amazon-access-delivery/round-1 --browser-channel msedge
.venv/Scripts/python.exe scripts/amazon_stability.py --manifest changes/021-amazon-us-gallery/live-cases-35.json --reports data/exports/amazon-access-delivery/round-1/report.json data/exports/amazon-access-delivery/round-2/report.json data/exports/amazon-access-delivery/round-3/report.json --output data/exports/amazon-access-delivery/summary.json
```

## 失败归因和已修正问题

- 保留4个持续404链接，不替换样本、不从总成功率里删除：B00B7GV8O2、B07M5SXDZM、B07GZWQ2YZ、B07JJC8NWP。404仅表示本次服务端访问链接不可用，不断言下架。
- 中间版本曾因完整页面脚本等待、浏览器排队与串行下载出现更多超时／部分结果，原始报告保留在 `amazon-access-stability/final-check`，未纳入最终代码重复性成绩。
- 清理优化后的上一组测试仍有 B07VD4Q84X 一次处理预算耗尽：识别11张、保存6张，状态为partial_failed／NETWORK_TIMEOUT。该条保留在 `amazon-access-final-stability/round-3/report.json`，不能因其他轮成功就抹去。
- 以上不是“解析规则完全没有识别图片”：应分别判断页面访问、图库识别、下载耗时和完整结束状态。

本批返回404的原始链接保留供核对：

- https://www.amazon.com/dp/B00B7GV8O2
- https://www.amazon.com/dp/B07M5SXDZM
- https://www.amazon.com/dp/B07GZWQ2YZ
- https://www.amazon.com/dp/B07JJC8NWP

映射回归链接：https://www.amazon.com/dp/B00PIZ8FOA 。

## 边界与仍需单独验收的项目

- 本机真实联网环境是Windows＋Edge。本轮不是生产同类Linux／bundled Chromium跨日验收；没有改变后台质量“未验收”的判定，亦未修改生产配置。
- 原生浏览器实际访问已恢复取得商品图库；真实亚马逊浏览器本轮若未出现普通继续按钮，按钮点击只能标注为模拟响应验证，不能声称现场按钮已经实测。
- 本轮真实浏览器未出现普通继续按钮，实际恢复路径是静态确认页→正常浏览器公开商品页；13种按钮／挑战状态机验证仍属于模拟响应。
- 35链接重复一致不等于独立人工标注的准确率／召回率。未完成逐张人工图库基准，不能宣称99%准确率或100%主图库召回。
- 进程级节流／会话／冷却尚不适用于未经验证的多实例部署。
- CAPTCHA与登录仍可能使公开请求失败；当前方案识别、停止和提示，不承诺绕过站点所有访问限制。
- 后端测试有既有Starlette/httpx弃用提醒；构建有既有大资源包提醒，均未导致检查失败。没有运行需外部PostgreSQL的完整 `backend/tests` 集成套件；本轮回归使用隔离测试与真实网络导入脚本。

## 页面证据

- 实际普通浏览器打开第五个商品的页面：`data/exports/amazon-access-feasibility/B00PIZ8FOA-before.png`。
- 此前静态公开访问收到的确认页面：`data/exports/amazon-normalization/amazon-access-confirmation.png`。
- 页面截图只用于解释页面状态，不作为产品参考图来源。实际参考图均下载自商品图库CDN。
