# 中国站匿名商品图库验证

2026-12-01，在本机现有固定网络运行实际导入器，使用临时数据库、关闭缓存。每站保留一个旧样本，加一个公开开发样本。两轮间隔超过站点五分钟冷却。测试到登录或验证页时结束。

| 站点 | 旧商品编号 | 新商品编号 | 两次结果 | 入库图片 |
|---|---|---|---|---:|
| 淘宝 | 989353253481 | 700114061578 | LOGIN_REQUIRED | 0 |
| 天猫 | 881280651752 | 630497811872 | LOGIN_REQUIRED | 0 |
| 1688 | 915539170209 | 914458196128 | VERIFICATION_REQUIRED | 0 |

原始报告位于工作区 data/exports/china-028/original/report.json 和 data/exports/china-028/development/report.json。每轮保存了实际返回的页面。

淘宝、天猫增加从桌面启动数据匹配 item.itemId 并读取 item.images 的候选路径；1688 以 tempModel.offerId 绑定 gallery.fields.offerImgList。按公开源码建立离线回归，尚缺本站匿名成功页和人工逐图核对。带显式规格参数的请求在缺少变体证据时返回 VARIANT_UNCONFIRMED。这三个平台的图片缓存仅允许完全相同且无显式规格参数的原始链接命中。中文商品页静态请求使用中文语言首选项。

实现参考：[淘宝页面结构记录](https://github.com/jackwener/OpenCLI/issues/2391)、[淘宝图库字段说明](https://github.com/JeremyDong22/ecommerce-skills/blob/main/taobao-skill/skills/taobao-product-scraper/references/taobao-known-issues.md)、[1688 商品相册组件](https://github.com/browser-act/skills/blob/main/solutions/ecommerce/1688-product-detail/scripts/extract-product-detail.py)。

三个站点分别为算法待验、离线回归通过、真实联网未取得图库、重复稳定性待验、人工质量待验。目标服务器沿用已有未通过记录，本轮仅本机。后端单测 201 项通过，移动链接识别变更后另跑商品站点专项 26 项通过。三个站点保持关闭。
