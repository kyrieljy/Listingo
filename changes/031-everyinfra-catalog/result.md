# EveryInfra 电商目录套图接入

核对日期 2026-12-03。适用范围为截图里的 EveryInfra 电商目录及已验证的淘宝、天猫同接口映射。站点仅在本机开放给管理员试用，管理员可单独暂停。各站适配版本、主副图口径和正式质量状态仍独立管理。 [EveryInfra 电商目录](https://everyinfra.com/market?category=ecommerce)

## 接入清单

| 平台 | 使用接口 | 绑定到商品的图片字段 |
|---|---|---|
| Amazon | 网页优先，EveryInfra `profile` 兜底 | `images` |
| TEMU | `profile` | `images`，过滤规格配图并提示部分结果 |
| 淘宝、天猫 | `taobao/product_detail` | `images` |
| 1688 | `alibaba1688/product_detail` | `images` |
| 得物 | `product_summary` | `images` |
| 京东 | `product_detail` | `image_urls` |
| 速卖通 | `product_detail` | `images` |
| 闲鱼 | `item_detail` | `images`，用数字商品编号查询 |
| eBay | `product_detail` | `images`，按刊登编号核对 |
| Etsy | `profile` | `images` |
| OLX 巴西站 | `product_detail` | `images` |
| Shopee | `product_specs` | `image_urls`，校验国家站和店铺编号 |
| Walmart | `profile` | `images` |
| Google 购物 | 公开目录仅提供搜索 | 暂无当前商品套图接口 |

Etsy、Walmart、Shopee 更换到套图接口并升级适配版本，旧单主图接口的报告保留在 030。Shopee 采用目录明确允许的印尼、新加坡、马来西亚、泰国、菲律宾、越南、台湾、巴西、墨西哥市场。eBay 按官方参数所列出示例开放美国、英国和德国。 [Etsy 端点清单](https://everyinfra.com/en/etsy-api) · [Shopee 商品资料文档](https://everyinfra.com/en/shopee-api/product_specs) · [Walmart 套图接口](https://everyinfra.com/en/walmart-api/profile) · [eBay 商品详情](https://everyinfra.com/en/ebay-api/product_detail)

## 接入交接

- 首页、批量托管和后台诊断继续共用解析任务。后端账单保留调用次数、估费、实扣和待核状态。Etsy 和 Walmart 每次官方标价 $0.001389；Shopee 商品资料为 $0.000556。
- 按来源固定图库字段和顺序。店铺、评价、详情长图和单条缩略图不能补入商品相册。保留当前规格不明、跨区域和部分结果状态。
- 文档字段、价格和参数来自官方公开目录。既有真实样本保留在 030，用于回归。正式独立样本、跨日稳定性、商品页逐图核对及目标服务器验收仍分开记录。
- [本机站点与平台输出](../../data/exports/everyinfra-switch-20261203/catalog-admin-sites.json)记录实际启用状态。普通用户和访客仍由原有权限规则拦截。没有发布到生产。

## 本机真实接口结果

| 样本 | 入库图 | 实扣 USD | 结果 |
|---|---:|---:|---|
| [etsy](../../data/exports/everyinfra-switch-20261203/catalog-live-etsy.json) | 11 | $0.001389 | 档案接口返回相册 |
| [shopee-sg](../../data/exports/everyinfra-switch-20261203/catalog-live-shopee-sg.json) | 9 | $0.000556 | 商品资料接口返回相册 |
| [shopee-id](../../data/exports/everyinfra-switch-20261203/catalog-live-shopee-id.json) | 9 | $0.000556 | 商品资料接口返回相册 |
| [olx](../../data/exports/everyinfra-switch-20261203/catalog-live-olx.json) | 5 | $0.001194 | 刊登详情返回相册 |
| [xianyu](../../data/exports/everyinfra-switch-20261203/catalog-live-xianyu.json) | 0 | $0.000000 | 供应商返回空商品结果 |
| [walmart](../../data/exports/everyinfra-switch-20261203/catalog-live-walmart.json) | 0 | $0.001389 | 原翻新耳机样本未返回可用相册 |
| [walmart-supplement](../../data/exports/everyinfra-switch-20261203/catalog-live-walmart-supplement.json) | 0 | $0.001389 | 商品页有多图，本次供方返回数组为空 |

本组逐笔确认实扣合计 $0.006473。原失败和补测样本分别保留。无法取得相册的请求显示明确错误，仍可由管理员使用链接测试。Walmart 补测的原商品页显示多图。 [Walmart 补测商品页](https://www.walmart.com/ip/770564602)

管理员 API 确认 14 个平台标识、32 个站点可用，统计含天猫别名及多国站点。首页站点清单和后台试用状态已用本机 Edge 核实。后端 212 项测试通过，补充后台相册数量诊断后重跑 38 项相关回归通过，前端 10 项相关测试和构建通过。

- [本机首页支持列表截图](../../data/exports/everyinfra-switch-20261203/catalog-workspace-ui.png)
