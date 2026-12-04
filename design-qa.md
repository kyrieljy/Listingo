# Listingo Design QA

## 2026-12-01 爆款复刻右侧静态展示专项

final result: passed

本结论仅覆盖本次欢迎展示区。下方历史报告原样保留，其状态不代表本次专项，也不因本次专项通过而被改写。

### 视觉依据与实际页面

- Source: `C:/Users/54901/AppData/Local/Temp/codex-clipboard-6a6716d5-e8ce-43c8-b227-c51a5869b549.png`（1536×972）；红框删除依据为 `codex-clipboard-616bdea8-b3cb-403c-9e61-d75f9d931ab4.png`；标签位置依据为 `codex-clipboard-549a0264-5850-417f-8079-2ff2123a5665.png`。
- 用户后续修改优先：默认灰底；标题缩小；音箱图片真实透明但保留卡片白底；“复刻生成”标签变窄并居中跨在上边框。
- Implementation: `http://127.0.0.1:5173/app/clone`，无任务、未登录状态，官方内置生图生成的八张商品图片。
- Final screenshot: `.codepilot-uploads/clone-showcase-qa/pc-final.jpg`（1905×1054，包含页脚的 full-page capture）。
- CSS viewport: 1920×1000、DPR 1。页面可用宽度受滚动条影响；比较只截右侧内容，不比较浏览器框架。组合图各面板统一缩放到最大900 CSS显示像素宽，不主张像素级一一对应。
- Full-view comparison: `.codepilot-uploads/clone-showcase-qa/comparison-final.jpg`。
- Focused card comparison: `.codepilot-uploads/clone-showcase-qa/comparison-cards-final.jpg`。

### 检查结果与迭代

- 结构与素材：原图、三张错落参考图、一大三小结果图及图标连接均已接入；八图加载成功，无占位素材。说明段、括号补充和底部三步卡片已删除。
- 第一轮 PC 检查发现：卡片高度按整个窗口计算导致右侧窄栏比例偏高；改为依赖内容区宽度的 cqw 单位。最终卡片比例见 focused comparison。
- 手机原图最初图片盒高282、父盒高242，存在溢出隐患；改为图片绝对定位并 object-fit:contain 后，两者高度均242，商品完整。
- 灰底使用现有 `--canvas`（实测 rgb(242,243,245)）；原图卡片内白底实测 rgb(255,255,255)。紫色波浪背景已停用。
- 音箱源 WebP 已验证 RGBA、alpha范围(0,255)，保留原白底身份图及透明编辑记录。没有使用用户API或用户计费链路。
- 标题最终 PC 最大42px、手机32px；PC标签宽173px、结果卡宽约486px，标签上下跨过边框；手机标签宽158px、卡片宽312px，同样跨边框。
- 1920、1440、1280宽度及390手机宽度检查无页面横向溢出。手机纵向滚动可看到结果拼图；侧栏语言设置可切换，随后已恢复原值。
- 128项已有前端测试与新增2项展示/结果切换测试通过；新增测试覆盖无任务静态展示、恢复结果隐藏演示、开始新任务恢复演示。最终类型检查及构建通过。

### 已知限制

- 本地后端未运行：订阅和站点列表接口返回服务不可用，控制台有既有 mounted-hook/API 错误。本次没有修改这些接口，未进行真实登录、商品解析、付费生图或生产验收。
- 构建保留已有的大分包提示，不影响本次静态素材加载。
- 早期 viewport JPEG截图出现临时低分辨率；最终使用可见浏览器的 full-page capture，已重新生成并检查清晰对比图。
- 没有剩余 P0/P1/P2 视觉问题；生成摄影图与参考图中的商品细节并非同一原始照片，属于按参考重新生成素材的预期差异。
- 未提交Git，未发布生产。

---

## 历史报告（保留）

# Listingo Design QA

final result: blocked

## Source Of Truth

- Repository source under `backend/app/**` and `frontend/src/**`.
- Runtime Prompt source files under `backend/app/prompts/**`.
- Local SQLite active Prompt versions are used only to confirm the current local runtime content before push.
- Historical runtime data, uploaded assets, generated results, encrypted keys, SMS credentials and user data are not source assets and must not be committed.

## Current Verified Product Facts

- Source Provider catalog now contains 47 presets: 3 LLM providers plus 44 image/video media providers across HelloBabyGo, fal.ai, Runware, OpenRouter, Atlas Cloud, Replicate, WaveSpeedAI, Kie.ai, CometAPI and API Models.
- Local SQLite may retain 5 legacy media Provider records from older Yunwu/Shengsuanyun configurations; they are runtime compatibility records, not the new source catalog.
- Provider routing is controlled by route chain slots `primary`, `backup1`, `backup2`, `backup3`, `backup4`; legacy `fallback` is normalized to `backup1`.
- Runtime Prompt roster contains 8 source-backed assets: `ecommerce-meta`, `aplus-meta`, `product-vision`, `copywriting-assist`, `edit-rewrite`, `image-text-edit`, `content-safety-review`, `ecommerce-video-meta-15s`.
- `aplus-meta` uses `backend/app/prompts/aplus_meta_prompt_0729.md`.
- `image-quality-review` may remain in a local SQLite database as a legacy prompt record, but current runtime Workflows do not call it.
- Admin Prompt tests can run LLM output tests and full-chain tests. Full-chain test jobs are flagged `is_admin_test=true` and filtered out of public task history.
- Video Live uses Seedance 2.0 through the `video` Provider route chain and current Provider adapters.
- Account center, auth modals, subscription plans, quota display, SMS settings, notifications, OCR text editing, AI watermark downloads, batch hosting, and admin monitoring are now part of the implemented surface.

## UI And Interaction Checks To Preserve

- `/app` remains the front office workspace with four phase entries.
- `/admin` remains the local operations console for Provider, Workflow, Prompt, logs, users, subscriptions, SMS, OCR, runtime settings and monitoring.
- The top bar supports logged-out CTA, logged-in avatar menu, account center, pricing and admin entry for admins.
- The A+ panel supports counted module selection and output target selection.
- The workspace supports suite/A+ batch hosting entry points and batch history.
- Suite and A+ generated images support OCR text detection and text-only edit versions.
- Download controls must respect paid/no-watermark access rules.
- The admin Provider page exposes route-role grouping, route completeness and group health checks.
- The admin Prompt page exposes upload, version activation, LLM test and full-chain test controls.
- Mobile layout must avoid horizontal overflow and keep phase navigation usable.

## 2026-08-13 Account Center Prototype QA

- Source visual truth path: `C:\Users\54901\.codex\generated_images\019ffb42-8765-7570-84ee-5164eb165478\call_fstY4X8EsdYRgP4vWP1xUVxQ.png`.
- Implementation target: `http://127.0.0.1:5173/app/suite`, account avatar dropdown, and `AccountModal` tabs.
- Implementation screenshot path: not captured.
- Viewport: intended desktop comparison at the source image's wide desktop state.
- Source pixels: `1718 x 1000` from the selected generated prototype.
- Implementation pixels / CSS size / density normalization: unavailable because Browser screenshot output did not return evidence.
- State: logged-in top-right avatar menu open, then personal center modal on each tab.
- Full-view comparison evidence: blocked; in-app Browser calls executed but returned no DOM, console, or screenshot payload.
- Focused region comparison evidence: blocked for avatar menu, account information, account settings, task history pagination, message center counts, and privacy toggles.
- Primary interactions tested by build-level checks: TypeScript compilation and production build passed; rendered browser interaction could not be observed.
- Console errors checked: blocked; Browser console output unavailable.

**Findings**
- [P1] Browser-rendered visual QA is not captured.
  Location: account center and avatar dropdown.
  Evidence: the source prototype is available, but the in-app Browser tool returned no inspectable screenshot/DOM output for the running local app.
  Impact: fidelity can be checked from code and build output, but cannot honestly be marked as visually passed.
  Fix: rerun visual QA once Browser output is available, capturing the dropdown open state and each account modal tab.

**Implementation Checklist**
- Capture the avatar dropdown open state and compare against the prototype's right-side menu.
- Capture `账户信息`, `套餐额度`, `账号设置`, `任务历史`, `消息中心`, and `隐私设置` modal states.
- Verify row clicks from the dropdown land on the corresponding modal tab.
- Verify task pagination stays fixed-height at 5 rows per page.
- Verify unread/read counts update after clicking an unread message.

Comparison history: first QA attempt blocked by missing browser-rendered evidence; no visual pass claimed.

## 2026-08-07 Auth UI QA

- Source references: user-provided auth button, login, account avatar and pricing modal screenshots.
- Verified in local browser at `http://127.0.0.1:5174/app/suite`.
- Logged-out state hides the History entry and shows the animated black arrow login/register CTA.
- Login/register CTA defaults to a 42px black circular arrow plus text; only pointer hover expands the black shape into a pill, while keyboard focus keeps the default shape with focus treatment.
- Login modal uses a light purple left panel with the Listingo logo and a larger local landscape WebGL water-ripple image; the ripple shader distorts the whole image with white light/shadow, and the surrounding dotted background, card border, heavy white frame, prior left-side marketing copy and stats are removed.
- Auth modal title subcopy is removed across login and registration states.
- Password login no longer asks for a bound phone number; password registration shows no explicit step indicator, uses `注册` for the credential submit state, then switches to phone verification with `完成注册`.
- Logged-in topbar shows only a circular avatar trigger; the account dropdown still exposes profile, billing and admin entry where applicable.
- Pricing cards are white by default and turn purple only on hover/focus with scale/translate animation.
- Validation completed: frontend production build passed, frontend Vitest passed, browser smoke check reported zero console errors.

## 2026-08-14 Doc And Prompt Sync QA

- Docs updated: `README.md`, `TECH_STACK.md`, `SPEC.md`, `开发计划.md`, `TASKS.md`, `design-qa.md`.
- Stale references corrected:
  - Prompt docs now state 8 source-backed runtime assets, including `image-text-edit`.
  - Provider docs now state 47 source Provider presets and separate legacy DB records from source facts.
  - Route docs now use `primary` and `backup1`-`backup4`.
  - Product docs now include auth, subscriptions, quota, mock orders, SMS, notifications, monitoring, OCR text editing, watermarks and batch hosting.
  - Deployment docs now call out backend requirements reinstall, frontend dependency install/build, Alembic upgrade and service restart.
- Validation completed before commit: 8 source Prompt files match local SQLite active versions; backend Pytest `163 passed`; frontend Vitest `94 passed`; frontend production build passed with known Vite large-chunk/plugin-timing warnings; Alembic has single head `4d5e6f7a8b9c`; staged-file safety check remains required immediately before commit.

## Known Residual Risk

- Full paid Live validation still requires valid API keys and, for video/image reference flows, a public `LISTINGO_PUBLIC_ASSET_BASE_URL`.
- Server runtime Provider keys, SMS credentials, user data and enabled route choices are intentionally not synchronized through Git.
- The frontend production build may continue to warn about a large bundled chunk; this is a known local-demo performance warning, not a functional failure.


## 2026-12-01 爆款复刻左侧参数栏统一

final result: passed

- 依据：本地套图、A+ 参数栏实际截图及现有 form-section、section-title、field-grid、generate-button 样式；截图 `.codepilot-uploads/clone-sidebar-qa/suite-reference.jpg`、`aplus-reference.jpg`。
- 最终页面：`http://127.0.0.1:5173/app/clone`，PC 1440×1000、手机390×844。PC 截图 `clone-pc-final.jpg`；手机抽屉截图 `clone-mobile.jpg`；三栏对照 `sidebar-comparison.jpg`（统一按 x72..470 裁出参考左栏，按原尺寸并排比较）。
- 编号分区、细分隔线、398px 左栏宽度、白底输入、126px 上传区、表单标签、底部生成按钮及禁用态均与套图/A+ 对齐。支持站点说明折叠，原两条链接图片高度保留。
- 已验证自定义语言折叠后保留、生成偏好切换及还原、手机抽屉打开、无横向溢出；12项相关组件测试通过，类型检查和生产构建通过。
- 既有本地后端未运行，站点/订阅接口不可用；未验证真实解析及生图。曾因开发服务器停止导致预览无法连接，恢复本机Vite服务后已重新打开页面并保存最终截图。
- 右侧展示素材及已有任务逻辑不作改动。无剩余P0/P1/P2视觉问题；未提交Git或生产发布。


## 2026-12-01 耳机参考图库差异化修正

final result: passed

- 用户反馈：原三张耳机参考图角度变化不明显，堆叠后近似重复。
- 保留中间完整主图；官方内置生图生成左侧耳垫/金属连接件特写及右侧木桌/笔记本/绿植场景。均采用同一耳机身份参考。
- 页面已改用 headphones-detail.webp / headphones-1.webp / headphones-lifestyle.webp，三者实际加载成功，屏幕阅读描述同步区分。
- PC1920×1000截图：`.codepilot-uploads/clone-showcase-qa/headphones-distinct-pc.jpg`。实际叠图左露出耳垫纹理，右露出木桌绿植，主图保持完整商品，差异可直接辨认。
- 类型检查与构建通过；未改业务接口、未提交或发布。
