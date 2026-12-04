# 目标服务器只读核查

2026-12-01，使用当前Windows用户OpenSSH代理，独立验证 whoami=ubuntu，hostname=VM-0-7-ubuntu。

- 工作目录 /opt/listingo-release，提交 386272cc5a10bbd732588d30f10ef0d9a786a9ce。
- git status --short 无输出。
- 后端 listingo-backend:386272c，前端 listingo-frontend:386272c，Redis 7.4-alpine。
- 后端实际镜像 sha256:b44e1081643ef75a9c295064b5b289a21668728b34a4ececfc1ab36f5d85062c。
- 后端Python 3.10.22，importlib.util.find_spec('playwright') 为 None。

浏览器依赖缺失，目标环境完整解析未通过。未把本机Edge测试当Linux/Chromium测试。前次025已记录构建入口为备份覆盖配置，本轮未重新核对覆盖文件内容、DNS/TLS/CDN与新平台逐站网络，保持待验证。未改任何生产文件、数据库、依赖或容器。
本机无docker命令；沙箱读取WSL清单被拒绝，尚未建立同类隔离Linux环境。

## 本轮后续只读证据

实际覆盖配置中 backend.build.dockerfile=/opt/listingo-backups/build/backend.Dockerfile；前后端镜像标签均为386272c。一次容器标签格式化查询因命令引号错误未得到结果，未将其计为成功；覆盖配置构建入口由单独只读字段查询确认。

server-network.json：每个平台开发样本一次DNS→TCP→TLS→HTTP响应头检查，不跟随重定向、不下载图库。TEMU、淘宝、天猫均收到200；拼多多和1688首选排序后的IPv6无路由。独立server-network-ipv4.json保留跟进结果：这两站IPv4均收到200。以上仅为网络响应头证据，无法说明页面内容是商品页、登录页或验证页；CDN仍无新平台成功图库样本可验收。

本地公共请求增加“全部地址先通过公网校验，再优先公共IPv4”策略，并测试混合私网DNS仍拒绝。本轮没有将这个补丁安装到服务器。
