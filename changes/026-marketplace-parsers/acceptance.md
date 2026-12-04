# 正式验收使用约定

holdout-templates 是空模板，不是已冻结独立样本。正式清单结构为 site、independent、audit_zero_overlap、frozen_at（带时区ISO时间）、implementation_sha256、cases。
各case包含 id、url、source、category、human_reviewed、reviewed_by、expected_identities（人工逐图标注的当前主副图identity集合）。冻结之前必须收集新商品并审计与 development.json、历史020、025等回归材料零重合。

真实运行仍使用 scripts/clone_parser_smoke.py 的列表格式cases；从已冻结对象的cases导出列表，不修改链接或换失败样本。每轮新输出目录，Linux默认Chromium，关闭缓存。

汇总：
```powershell
.venv/Scripts/python.exe scripts/product_acceptance.py --manifest changes/026-marketplace-parsers/holdout-templates/temu_us.json --reports <round1/report.json> <round2/report.json> <round3/report.json> --output data/exports/marketplace-026/temu-us-acceptance.json
```
模板、旧实现指纹、缓存、重复轮次、跨站混合、未标注、缺少Linux或跨日证据均不得通过。服务器验收另列；汇总不自动开放站点，不修改 product_release.json。
