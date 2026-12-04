# Walmart 与 TEMU 图库修复

本机核验日期 2026-12-03。得物、闲鱼从工作台、后台开关和供应商定价目录移除，解析提交与后台诊断入口均验证拒绝。历史解析及费用继续保留。本机管理员可用范围从 32 个站点调整为 30 个站点。

## Walmart

原失败样本是商品编号 770564602。供应商 `profile` 回执返回 HTTP 200，提供商品编号、名称和价格等字段，但回执里没有 `images` 或 `image_url`。用原幂等键复查确认命中同一回执。 [Walmart 接口说明](https://everyinfra.com/en/walmart-api) · [原回执字段](../../data/exports/everyinfra-switch-20261203/walmart-response-shape.json)

图库接口已返回可核实主图时直接采用并标为部分结果。确认商品身份但连主图也没有时，才补调一次官方 `product_detail`。主图兜底要求同一商品编号及图片来源校验，单张标记为部分结果。请求分别记录接口、请求编号及扣费，重试沿用回执，未知提交不发第二笔。[详情接口](https://everyinfra.com/en/walmart-api/product_detail)

在原任务重试时，已复用历史 `profile`，只新增一笔 `product_detail`，取得 1 张主图。新增实扣 $0.001389，两条接口皆需调用时标价合计 $0.002778。完整副图仍取决于供应商的相册字段。 [后台解析证据](../../data/exports/everyinfra-switch-20261203/gallery-repair-walmart-retry.json)

## TEMU

`profile` 的相册与选项图存在大量重叠。接口的选项只有名称、属性和图片，未提供可核实的选中 SKU 及其完整相册。本次保留供应商明确给出的商品主图，即使它与选项图重叠。其余归属待核验的规格图继续过滤，结果保留部分状态。英国、德国、日本、巴西样本仍返回 USD。 [TEMU 详情接口](https://everyinfra.com/en/temu-api/profile)

| 国家站 | 接口相册 | 与规格配图重叠 | 已入库 | 结果 |
|---|---:|---:|---:|---|
| 美国 | 27 | 26 | 1 | [部分结果](../../data/exports/everyinfra-switch-20261203/gallery-repair-temu-us.json) |
| 英国 | 8 | 7 | 1 | [部分结果](../../data/exports/everyinfra-switch-20261203/gallery-repair-temu-uk-extra.json) |
| 德国 | 8 | 7 | 1 | [部分结果](../../data/exports/everyinfra-switch-20261203/gallery-repair-temu-de-extra.json) |
| 日本 | 2 | 1 | 1 | [部分结果](../../data/exports/everyinfra-switch-20261203/gallery-repair-temu-jp.json) |
| 巴西 | 6 | 5 | 1 | [部分结果](../../data/exports/everyinfra-switch-20261203/gallery-repair-temu-br.json) |

五站用原测试样本复测，均保留 1 张经核实的商品主图。使用幂等键复查回执均报告重放。TEMU 新增实扣共 $0.011945，加上 Walmart 的一次新调用，合计 $0.013334。

## 本机验证

- 迁移前已备份 PostgreSQL，随后升级至 `e7f8091a2b3c`。
- Walmart 和 TEMU 均保留本机管理员试用。独立套图质量、稳定性及目标服务器验收仍待完成。
- 后端全量回归和前端构建通过。无 Git 提交或生产发布。
