# EveryInfra 本机管理员内测报告

日期 2026-12-03，北京时间。依据冻结的一站一链接开发回归样本，分别记录网页主路径、指定接口诊断和前端操作。正式独立样本、跨日稳定性和目标服务器验收仍在待办。

## 后续管理员试用

经确认，本机向管理员额外开放 TEMU 美国、英国、德国、日本、巴西，以及淘宝、1688 中国站。以下表格保留开放前的单样本验收结果。后台标明完整套图待核验，网站继续按已有识别规则返回部分结果，普通用户和访客无法使用。

## 本机可用范围

- Amazon 美国、英国、德国、日本、巴西继续开放给管理员。首页美国站真实网页导入 7 张，刷新维持默认全选。托管英国、德国、日本、巴西分别导入 2、10、8、2 张，页面恢复验证通过。五个网页主路径均记录 0 次 EveryInfra 调用。
- eBay 美国站在同一商品链接上将出站图片 ID 按顺序与 [商品页轮播](https://www.ebay.com/itm/133576802017) 核对，11 张全部匹配，已开放本机管理员内测。供应商图片大小与扩展名可能不同，核对使用 CDN 原始图片 ID。
- 游客移动视口和普通用户桌面视口均看到置灰入口和「即将上线」。游客访问解析 API 返回 401。登录普通用户绕过页面访问解析、生成、批量托管 API 均返回 403。
- [后台链接解析管理](http://127.0.0.1:5173/admin/link-parsers) 可保存或更换单 Key，查询余额、调整 USD 报价、预算、限速和并发，查看原链接、最终链接、调用任务编号、图片和历史账单。凭证已加密保存并通过重启后的连接测试。本地日预算初始为 $0.25，共享账户并发为 1，供方账户限速 60 次/分钟。

## EveryInfra 指定接口结果

| 站点 | 开发样本 | 合格图片 | 开始处理至结束 | 确认扣费 USD | 开放状态 | 证据或原因 |
|---|---|---:|---:|---:|---|---|
| Amazon 美国站 | [商品链接](https://www.amazon.com/dp/B06X9NQ8GX) | 7 | 29.11s | $0.001389 | 本机管理员开放 | 供应商回图，网页主路径另测通过 |
| Amazon 英国站 | [商品链接](https://www.amazon.co.uk/dp/0385534248) | 0 | 0.20s | 待核 | 本机管理员开放 | 提交结果未知，按单待对账 |
| Amazon 德国站 | [商品链接](https://www.amazon.de/dp/B0DWDGVHM6) | 10 | 16.92s | $0.001389 | 本机管理员开放 | 供应商回图，网页主路径另测通过 |
| Amazon 日本站 | [商品链接](https://www.amazon.co.jp/dp/B010CK58K4) | 8 | 33.28s | $0.001389 | 本机管理员开放 | 供应商地区证据不足，网页主路径另测通过 |
| Amazon 巴西站 | [商品链接](https://www.amazon.com.br/dp/B082DK55GW) | 2 | 42.81s | $0.001389 | 本机管理员开放 | 供应商回图，网页主路径另测通过 |
| TEMU 美国站 | [商品链接](https://www.temu.com/us/1pc-personalized-dults-tumbler-with-name-custom--1-1-design-304-stainless-steel-g-601101570944729.html) | 1 | 12.03s | $0.002389 | 关闭 | 相册与规格图片重叠，地区证据不足 |
| TEMU 英国站 | [商品链接](https://www.temu.com/uk/retro-colorful-gphic-11oz--novelty-mug-inspitional-quote-you-are--of--print-with-ow-stars-hearts-flowers-decor-multiple-specifications--perfect-for-daily-drinks-home-office-use-g-606739239927255.html) | 1 | 22.48s | $0.002389 | 关闭 | 相册与规格图片重叠，返回 USD |
| TEMU 德国站 | [商品链接](https://www.temu.com/de/individuelle-26-buchstaben-namens-tasse-personalisierte-keramik-kaffeetasse-mit-anna-design-ideal-fur-weihnachten-muttertag-und-weihnachtsgeschenke-wiederverwendbar-nur-handwasche-weihnachtsgeschenkidee-personalisierte-tasse-dauerhafte-keramik-kaffeetasse-g-601099667234730.html) | 1 | 31.70s | $0.002389 | 关闭 | 相册与规格图片重叠，返回 USD |
| TEMU 日本站 | [商品链接](https://www.temu.com/jp/%E6%96%AD%E7%86%B1-%E6%BC%8F%E3%82%8C%E9%98%B2%E6%AD%A2%E3%82%BB%E3%83%9E%E3%82%B0%E3%82%AB%E3%83%83%E3%83%97-%E8%93%8B%E4%BB%98%E3%81%8D-%E5%86%8D%E5%88%A9%E7%94%A8%E5%8F%AF%E8%83%BD%E3%81%AA%E4%BF%9D%E6%B8%A9%E3%82%B3%E3%83%BC%E3%83%92%E3%83%BC%E3%82%AB%E3%83%83%E3%83%97-%E3%82%A2%E3%82%A4%E3%82%B9%E3%82%B3%E3%83%BC%E3%83%92%E3%83%BC-%E7%B4%85%E8%8C%B6-%E3%82%B8%E3%83%A5%E3%83%BC%E3%82%B9-%E3%82%B9%E3%83%BC%E3%83%97%E3%81%AB%E6%9C%80%E9%81%A9-%E6%89%8B%E6%B4%97%E3%81%84%E5%B0%82%E7%94%A8-%E3%82%AA%E3%83%95%E3%82%A3%E3%82%B9%E3%82%84%E3%82%AE%E3%83%95%E3%83%88%E3%81%AB%E3%83%88-%E3%83%9B%E3%83%83%E3%83%88-%E9%A3%B2%E6%96%99%E3%81%AB%E6%9C%80%E9%81%A9-g-601099907254674.html) | 1 | 36.61s | $0.002389 | 关闭 | 相册与规格图片重叠，返回 USD |
| TEMU 巴西站 | [商品链接](https://www.temu.com/br/smart--with-led-display-touch-temperature-control-portable-and-leak-proof--color-options-black-silvery-blue-red-white--outdoors--use-office-hydration-outdoor-drinkware-modern--compact-container--insulation-durable-construction--insulated-tumbler-office-workers--g-601102978423895.html) | 1 | 16.50s | $0.002389 | 关闭 | 相册与规格图片重叠，返回 USD |
| 淘宝 | [商品链接](https://item.taobao.com/item.htm?id=700114061578) | 2 | 7.23s | 待核 | 待核验 | 商品编号匹配，匿名商品页跳转登录 |
| 天猫 | [商品链接](https://detail.tmall.com/item.htm?id=881280651752) | 5 | 21.25s | 待核 | 待核验 | 同编号淘宝域名映射，匿名商品页跳转登录 |
| 1688 | [商品链接](https://detail.1688.com/offer/915539170209.html) | 5 | 93.22s | 待核 | 待核验 | 商品编号匹配，商品相册与详情字段已隔离，匿名商品页跳转登录 |
| 京东 | [商品链接](https://item.jd.com/100012043978.html) | 7 | 27.11s | $0.002444 | 关闭 | 图和规格图重叠，返回部分图 |
| 速卖通 | [商品链接](https://www.aliexpress.com/item/3256806025886958.html) | 4 | 38.11s | $0.001389 | 关闭 | 图和规格图重叠，返回部分图 |
| 闲鱼 | [商品链接](https://www.goofish.com/item?categoryId=0&id=1066323490724) | 0 | 78.08s | $0.000000 | 关闭 | 无商品详情结果 |
| eBay 美国站 | [商品链接](https://www.ebay.com/itm/133576802017) | 11 | 17.77s | $0.000958 | 本机管理员开放 | 商品页的 11 张轮播图片编号和顺序完全一致 |
| Etsy | [商品链接](https://www.etsy.com/listing/1691101525/personalized-20-oz-tumbler-custom-name) | 0 | 11.97s | $0.001389 | 关闭 | 未返回可核对相册 |
| OLX 巴西站 | [商品链接](https://go.olx.com.br/grande-goiania-e-anapolis/celulares/iphone-15-pro-max-white-titanium-1331424006) | 0 | 75.22s | 待核 | 关闭 | 供应商响应未确认，按单待核 |
| Shopee 印尼站 | [商品链接](https://shopee.co.id/Puppy-Casing-Hp-Untuk-IPhone-11-12-13-14-15-16-Pro-Max-XR-X-XS-Max-Case-Kucing-Petelur-Luxury-Leather-Colorful-Painted-Protective-Phone-Cover-i.1003966504.53252749487) | 0 | 66.62s | $0.001389 | 关闭 | 未返回可核对相册 |
| Walmart 美国站 | [商品链接](https://www.walmart.com/ip/Apple-AirPods-Pro-2nd-Generation/1752657021) | 0 | 82.61s | $0.001389 | 关闭 | 未返回可核对相册 |
| Craigslist 美国站 | [商品链接](https://sfbay.craigslist.org/sby/fuo/d/san-jose-chair/8009327247.html) | 0 | 10.05s | $0.000556 | 关闭 | 返回链接身份未通过核对 |
| 得物 | [商品链接](https://m.dewu.com/router/product/ProductDetail?spuId=1547881) | 6 | 14.31s | $0.005556 | 待核验 | 概要接口返回 6 张，商品主页未提取到可核验轮播 |
| 拼多多中国站 | — | — | — | — | 关闭 | EveryInfra 公开目录未列出可用详情能力 |

上表共 23 次商品详情调用，逐笔已确认费用 **$0.032571**，5 笔金额待核，其中淘宝、天猫和 1688 的免费任务查询已确认结算状态为已扣费。余额快照差值不能分配给未知调用。另有两笔 eBay 托管验收调用，合计实扣 $0.001916，修复后用原天猫链接重新执行一次真实异步验收，仍落库 5 张，并记录单次实扣 $0.004500。本轮逐笔已确认合计 $0.038987。后台留下待核记录，新提交在保存任务编号时同时保存提交回执，并使用供应商幂等标识。已知异步任务只续查，已有图库的重试复用图库。每站实际入库图和耗时、请求编号、待核状态详见本机证据目录。

除明确开放的站点外，其余新增站点保持关闭。淘宝、天猫和 1688 的相册分别下载 2、5、5 张。匿名商品页跳登录，套图仍待页面逐张核对。TEMU 五站各保留 1 张，图库和多个规格共享大量图片，部分站点返回统一 USD。得物商品概要包含多图，仍缺少商品页独立图库证据。Etsy、Shopee 和 Walmart 的本轮接口响应没有通过多图相册校验。拼多多未产生调用。

## 生成与恢复

- 本机配置有 Doubao Seed 2.0 Mini 参考图分析、Image 2.6 Flare 速度路线和 Image 2.6 Sunburst 质量路线。两条编辑路线各允许最多 7 张输入参考图，当前两个提示词的输出分辨率为 2K。后台显示生效模型、提示词与工作流版本，视觉请求写入执行日志。本机配置和模拟生成回归已通过。豆包官方确认 Mini 支持图片输入，当前网关的真实图片输入和 Image 2.6 出图仍待验证。 [火山引擎模型说明](https://docs.volcengine.com/docs/ark/model-release-announcement?lang=zh)
- 「参考风格」「高度复刻」「安全审查」和商品套图工作流均有生效版本。生成记录带提示词版本和 workflow ID，重试沿用已生成的分析提示，并只重试失败图片。
- 本机 PostgreSQL 17.12 已备份并增量迁移至 `d6e7f8091a2b`。在隔离事务内演练了两段迁移的降级和重升，保留了 3 条样本费用记录并确认测试 schema 已回滚。本机以进程内队列运行，账单、任务、远程任务编号持久化在 PostgreSQL。Redis 共享队列路径在代码中保留，跨进程实际验证待完成。模拟回归覆盖远程任务保存后中断并续查，以及提交结果未知时释放并发且避免重发。
- 本地改动未提交和发布。正式质量、生产 PostgreSQL/Redis 环境及生产发布待验收。

## 证据

- [本机逐站响应、图片和 UI 验证目录](../../data/exports/everyinfra-switch-20261203/)
- [Amazon 托管实测](../../data/exports/everyinfra-switch-20261203/batch-amazon.json)
- [eBay 托管实测](../../data/exports/everyinfra-switch-20261203/batch-ebay.json)
- [普通用户权限校验](../../data/exports/everyinfra-switch-20261203/permission-verification.json)
- [中国站与得物原页访问](../../data/exports/everyinfra-switch-20261203/storefront-verification.json)
- [后台配置核验](../../data/exports/everyinfra-switch-20261203/final-admin-verification.json)
- [后台截图](../../data/exports/everyinfra-switch-20261203/admin-ui.png)
- [托管选图截图](../../data/exports/everyinfra-switch-20261203/batch-ebay.png)
- [修复后天猫异步单次回执](../../data/exports/everyinfra-switch-20261203/tmall-receipt-verification.json)
- [本机数据库和费用核对](../../data/exports/everyinfra-switch-20261203/local-database-verification.json)
- [eBay 轮播图片 ID 对账](../../data/exports/everyinfra-switch-20261203/ebay-gallery-proof.json)
