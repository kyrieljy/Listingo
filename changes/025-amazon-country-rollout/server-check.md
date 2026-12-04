# 生产服务器只读核查（2026-12-01）

## 结论

当前生产容器不具备本地新解析链路所需的 Playwright 运行环境；服务器直连五国的结果也不稳定。本地 Windows／Edge 测试成绩不能作为服务器解析验收成绩。

本次仅检查现有容器、读取构建配置并请求公开页面／一张公开图片，没有安装依赖、重启服务、修改生产配置、访问业务数据库或调用生图模型。未执行 Git 暂存、提交、推送或部署。恢复了本机已有的 ssh-agent 服务，沿用其已保存的部署身份。

## 实际运行与构建入口

- SSH：ubuntu / VM-0-7-ubuntu。
- 生产工作树：`/opt/listingo-release`，提交 `386272c`，检查时无已跟踪文件改动。
- 前后端运行镜像：`listingo-frontend:386272c`、`listingo-backend:386272c`。
- 后端容器：Linux / Python 3.10.22；Playwright Python 包不可用，因此没有执行浏览器启动或确认按钮操作。
- 现网覆盖文件：`/opt/listingo-backups/production/compose.host.yaml`；实际后端 Dockerfile：`/opt/listingo-backups/build/backend.Dockerfile`。该构建文件未发现 Playwright／Chromium 安装步骤。
- 本地 `backend/Dockerfile` 已有 Chromium 及系统依赖安装步骤，但现网构建入口不会自动采用它。
- 服务器未配置解析专用固定网络出口，也未发现环境 HTTP 代理。本机 Windows 的现有出口不会自动出现在 Linux 上，更不能将本机代理的回环地址直接复制到服务器。

## 五国公开页面直连

每国同一链接请求两轮。这是环境冒烟检查，不是完整解析、图片召回率或稳定性验收。第二轮时间为北京时间 2026-12-01 16:32（UTC 08:32）；完整第二轮原始记录位于本地 `data/exports/amazon-multicountry/server-readonly-report.json`。

| 国家 | 测试商品 | 第一轮 | 第二轮 |
|---|---|---|---|
| 美国 | B00PIZ8FOA | HTTP 200，Continue shopping 普通确认页 | 同类普通确认页 |
| 英国 | B0D89TMBMZ | HTTP 200，普通确认页 | HTTP 200，出现商品图库标记 |
| 德国 | B00FH1B0G0 | HTTP 200，Weiter shoppen 普通确认页 | HTTP 200，出现商品图库标记 |
| 日本 | B09R1NN8M1 | DNS 结果未通过公网地址校验，未请求页面 | DNS 地址变化，连接失败，Network is unreachable |
| 巴西 | B00008XXY3 | HTTP 503 错误页 | HTTP 200，Continuar comprando 普通确认页 |

共享图片 CDN 样本两轮均 HTTP 200，返回 JPEG、65,087 字节。能下载该图片不代表所有商品图库均可访问。

日本站两轮 DNS 结果异常且变化，第二轮网络失败不能单独证明其唯一根因；需要可靠 DNS 及实际出口的分层诊断。巴西的 503 与普通确认页也不应一律写成验证码。

普通继续购物页与验证码不同：本地新实现可在严格表单识别后有限处理普通按钮。当前检查未部署该实现、未运行服务器浏览器，所以没有证据证明这些按钮在当前服务器上能够通过。验证码、登录和再次要求验证的处理仍按既定规则返回相应失败，不将验证页当作成功图库。

## 上线前必须补齐

1. 在真正生效的镜像构建入口安装与 Python Playwright 版本匹配的 Chromium 和 Linux 系统依赖；验证容器内浏览器启动。Linux 不依赖 Windows Edge 后备机制。
2. 验证服务器 DNS、TLS、网络出口和图片 CDN。需要固定出口时使用服务器可访问的明确配置，不复制本机回环代理，不关闭 TLS 或公网地址校验。
3. 在隔离 Linux 环境运行新解析代码，覆盖商品页、普通确认按钮、验证码、登录、503、DNS／超时和图片下载；保存实际解析图片，而非只看 HTTP 200。
4. 使用冻结商品集执行多轮、跨日全链路测试，按国家报告完整成功、部分结果和失败；未达门槛保持未验收。当前两轮冒烟检查不能替代该项。

以上为待实施条件，本次没有更改生产环境。
