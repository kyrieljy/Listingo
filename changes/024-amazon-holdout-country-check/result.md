# 独立新样本与国家站可复用性检查

日期：2026-12-01。只读公网、隔离测试数据库／本地文件；零生图模型调用、零生产数据库访问。没有修改解析实现、国家站开关或生产环境，没有Git暂存／提交／推送。

## 对旧成绩的纠正

原35个链接反复参与错误归因和规则修改，属于开发／回归集。三轮重复能检查重复性与访问稳定性，但不能充当独立、未见过的泛化测试集。后续若把本轮新失败用于修改，这批新样本也须转为回归集，另留下一批新链接验收。

本轮先冻结清单、审计重合、再运行：美国站30个新ASIN、7类商品，与旧changes、页面样本及历史JSON报告零重合；各国家站5条URL共20条用于初步可行性探索。跨国家站URL是新链接，但不承诺其ASIN在全球范围从未出现；例如英国站B00004OCJW曾有美国站旧回归链接。国家站探索不算最终盲测验收。

清单与实现摘要见audit.json。美国站清单SHA256：`35c3ef8270b7d647fce67a13bef1f2a10ab6a07017a85b9615217e811fbf09a1`。解析实现始终为 `d784e9516964d9d91140c42345d4e84c3820831c303cd30cf768f9a881e0ead5`，与上一轮一致；没有看结果改规则、重新跑完再将新成绩称为首轮。

## 美国站独立首轮

测试环境Windows／Edge；现有完整业务导入器，关闭缓存、临时SQLite、实际页面与实际CDN下载。任务由测试脚本批量执行，非前端页面点击端到端验收。

| 指标 | 结果 |
|---|---:|
| 冻结链接 | 30 |
| 完整成功 | 27 |
| 部分解析 | 0 |
| 404 | 3 |
| 实际图片 | 227 |
| 全输入可用率 | 90% |
| 总耗时P95 | 38.22秒 |

没有验证码、登录、限流、ASIN冲突或结构识别失败。原始失败链接保留，不替换、不从分母剔除：

- https://www.amazon.com/dp/B09B1CZYWR
- https://www.amazon.com/dp/B00005C550
- https://www.amazon.com/dp/B0002AR018

这是独立链接首轮可用性测试，尚无人工逐张图库基准，因此不宣称召回率／准确率达标，也不把30次首轮说成跨日长期稳定性验证。

## 国家站探索的层次

1. 现有产品链路是否允许：英国、德国、日本、加拿大默认均为SITE_DISABLED；浏览器amazon_host检查也不允许这些域名。没有为了测试而打开这些站点。
2. 公共抽取算法能否复用：单独以安全公开GET读取该国页面，调用现有图库抽取器并实际下载校验；遇真实验证、登录、限流或拒绝时停止该国家站后续探测，并将未尝试链接单列。没有执行其他国家站浏览器确认／动态兜底。
3. 完整国家站是否支持：本轮不据静态抽图成功判定支持，不发布开放状态。

20条均已实际请求，结果如下；原始证据见 `data/exports/amazon-holdout/countries/report.json`。

| 国家站 | 冻结链接／实际请求 | 静态取得图片的链接 | 实际图片 | 其余结果 | 产品默认开关 |
|---|---:|---:|---:|---|---|
| 英国 | 5／5 | 5 | 35 | 无 | SITE_DISABLED |
| 德国 | 5／5 | 4 | 33 | 1个404 | SITE_DISABLED |
| 日本 | 5／5 | 0 | 0 | 5个ConnectTimeout，未取得页面 | SITE_DISABLED |
| 加拿大 | 5／5 | 0 | 0 | 5个普通Continue shopping确认页，未进入图库 | SITE_DISABLED |
| 巴西（补充） | 5／1 | 0 | 0 | 首条葡语普通确认；其余4条按未知确认策略未请求 | SITE_DISABLED |

英国与德国已证明：部分公开页面的当前商品图库结构与下载能力可以复用。它们没有经过完整国家站浏览器／映射／缓存／后台链路，也没有独立逐图质量标注，不能因5个样本就开放整个国家站。英国样本主要是充电器，德国主要是外设与厨电，覆盖仍窄。

加拿大不是“已证明算法抽不到图库”：本轮只读静态请求尚未进入商品页；当前浏览器主导航明确拒绝amazon.ca，故不能擅自借用美国站完整兜底。普通确认和验证码必须区分，不能把这5条记成验证码破解失败。

日本失败发生在建立连接阶段，不是结构识别阶段。本机系统DNS当时返回IPv4 `69.63.180.173`、IPv6 `2a03:2880:f11a:83:face:b00c:0:25de`，该结果值得核查；向Google与Cloudflare公共DNS的独立对照也分别超时／连接错误，尚不足以确认DNS异常的成因。保留 `jp-dns-diagnostic.json`，需在可控网络／Linux环境复核。不能直接归因为日本站验证码、站点封锁或图库规则不兼容，也未修改系统DNS或用未验证IP绕过安全传输。

美国站与国家站探测的实现指纹均与冻结值一致；合并结果见 `data/exports/amazon-holdout/summary.json`。两种测试方法不同，不把30条完整链路与20条静态探索混成一个“全站成功率”。

### 巴西补充

按用户追加要求独立冻结 `brazil-probes.json` 的5条新巴西链接，保留原20条清单与audit.json不变；新清单摘要保存在brazil-audit.json。使用同一只读探测工具及同一解析实现，没有开放巴西站或修改现有规则。

实际请求 https://www.amazon.com.br/dp/B00008XXY3 后，返回标题Amazon.com.br、葡语按钮 **Continuar comprando**（继续购物）。表单GET、action为/errors_page/validateCaptcha、3个隐藏输入，无已识别验证码标记、无密码输入。因此记录为 `LOCALIZED_CONFIRMATION_UNHANDLED`，不能当作“已经遇到图片验证码”或“图库抽取算法失败”。

探测器对未知／未支持语言确认采取停止该国家站后续请求的策略：实际访问1条，后4条为 `not_attempted_after_access_restriction`，没有伪报5个网络失败，也未自动点击葡语按钮。当前浏览器amazon_host不允许amazon.com.br，因此现有美国站完整兜底也不能直接启用。

本轮巴西尚未取得商品页或图片，不能判断图库算法兼容性；后续需先补国家站域名与葡语普通确认适配，再验证剩余链接及独立新样本。原始页面和逐条结果：`data/exports/amazon-holdout/brazil/pages/br-B00008XXY3.html`、`data/exports/amazon-holdout/brazil/report.json`。此补充不覆盖先前四国汇总文件，不将未尝试输入计为已结束真实请求。

## 哪些可以复用，哪些必须按国家补齐

| 层次 | 当前证据与边界 | 开放其他国家站前的必要工作 |
|---|---|---|
| 安全传输、下载校验、哈希去重、顺序 | 属于公共能力，可复用 | 保持逐跳DNS／公网安全，不因加国家站放宽任意域名 |
| 主图库结构 | 现有colorImages.initial及受限DOM具有复用基础 | 每国检查图库、变体和混图过滤，不能用某一国结果推及全部国家 |
| 站点注册与版本 | 当前amazon_us独立，其余合并为amazon_other且关闭 | 各国独立site key、适配版本、暂停、并发、错误统计与质量验收 |
| 浏览器与规范链接 | 当前浏览器导航和canonical映射显式限定amazon.com | 改为目标国家的明确白名单；同国家映射规则，不把跨国跳转或其他SKU自动混合 |
| 普通确认和登录 | Continue shopping只识别英文；密码及部分验证码标记公共 | 按国家采集并测试本地语言的确认、Cookie同意、登录和挑战；未知交互不盲点 |
| 匿名会话、缓存与并发 | 当前仅US开放，singleflight／缓存主要按用户＋ASIN；协调器全局 | 必须按国家＋用户＋ASIN＋版本隔离，避免同ASIN跨国图、语言或变体串用；冷却也须按站点分隔 |
| 运营运维 | 当前US开放，其他国家合并未开放 | 每国独立成功／部分／失败／排队／浏览器回退／缓存统计，不混算后掩盖单国失败 |

因此结论是“公共能力可复用，需要各国家站配置和差异适配”，不能仅把域名放进白名单就说全国家通用；也没有证据要求每个国家从零重写全部算法。

## 后续验收数据规则

- 开发集：合成HTML、已保存页面、已暴露失败，用于修改。
- 回归集：旧35与以后已经用于调试的样本，防止修复回退。
- 独立测试集：修改完成后冻结新的商品与链接，覆盖不同商品、变体和页面结构；首次结果完整保留。任何失败都不能靠换链接抬高成绩。
- 新国家站需先完成差异适配，再用各国独立新样本跑完整导入；不能将本轮静态探索当成正式验收。需要另测多链接合并、同ASIN跨国家缓存隔离、站点冷却互不影响、重试和后台统计。
- 真实可用率与人工图库准确率／召回率分别验收；正式稳定性仍需Linux／Chromium同类环境、多时段／跨日，不用一次新样本成功代替。

## 可重复执行

```powershell
.venv/Scripts/python.exe scripts/clone_parser_smoke.py --cases changes/024-amazon-holdout-country-check/us-holdout.json --output data/exports/amazon-holdout/us-round-1 --browser-channel msedge
.venv/Scripts/python.exe scripts/amazon_country_probe.py --cases changes/024-amazon-holdout-country-check/country-probes.json --output data/exports/amazon-holdout/countries
.venv/Scripts/python.exe scripts/amazon_country_probe.py --cases changes/024-amazon-holdout-country-check/brazil-probes.json --output data/exports/amazon-holdout/brazil
.venv/Scripts/python.exe -m pytest backend/unit_tests -q
```

再次执行请用新输出目录，保留首次报告。新增测试工具及回归共135项通过。本轮未改前端，未重复无关构建。
