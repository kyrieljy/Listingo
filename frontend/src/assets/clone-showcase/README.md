# 爆款复刻欢迎展示素材

所有商品摄影图均使用官方内置 `image_gen` 工具生成；没有调用 Listingo 的 Provider、用户 API 或用户计费链路。工具不暴露可选择的具体模型版本。

页面组件：`CloneWelcomeShowcase.vue`。这些文件只用于静态演示，不参与参考图选择、解析或生成任务。

| 文件 | 内容与提示词摘要 |
| --- | --- |
| `speaker-source.webp` | 无品牌黑金复古音箱，黑色皮革外壳、黑色网罩、细金边、顶部三金旋钮、完整短脚，三分之四视角。最终版本按用户要求编辑为真实透明背景。 |
| `headphones-1.webp` | 奶油米色包耳无线耳机，皮革头梁、香槟金属连接件，圆形米色石台，暖沙色背景、斜射日光、植物叶影；无文字和品牌。 |
| `headphones-detail.webp` | 同款耳机耳罩皮革与香槟金连接件微距，左侧大面积纹理，在后排左侧露出部分也可辨认。 |
| `headphones-lifestyle.webp` | 同款耳机横躺木桌，笔记本电脑与右侧绿植，区别于石台站立主图。 |
| `speaker-scene.webp` | 原音箱作为身份参考，完整商品置于米色石材圆台，竖幅3:4，商品占画面宽度约64%，斜射窗光与柔和阴影。 |
| `speaker-controls.webp` | 同一音箱的顶部三个金色旋钮及黑色皮革特写，暖色日光，无品牌和文字。 |
| `speaker-texture.webp` | 同一音箱右上角的金色前面板边框、网罩和皮革微距，暖色日光，无文字。 |
| `speaker-interior.webp` | 同一完整音箱置于木桌，左侧绿植，米色室内和自然斜射光，无文字。 |

音箱各图的生成原文件与提示词摘要见对应 `*.metadata.json`；两张特写另保留完整 `*.prompt.txt`。`source-original.png` 是最初白底音箱身份参考，`headphones-original.png` 是耳机身份参考，不在页面中加载。

`backdrop.webp` 是最初生成的浅紫色波浪背景备选；用户随后要求使用套图、A+ 相同的默认灰底，页面已移除该素材引用，使用现有 `--canvas` 颜色变量。

原先仅改变角度的 `headphones-2.webp`、`headphones-3.webp` 已不在页面引用；保留为早期素材记录。
