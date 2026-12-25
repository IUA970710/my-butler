# 自动记账 OCR 准确率提升：行业方案与落地路线（2026-12-25 调研）

## 0. 一句话结论

OCR 准确率一直上不去，通常**不是换模型能解决的**：在支付/外卖截图场景，行业公认定量结论是「**像素预处理 > 版面与字段抽取 > 后处理校验 > 换更大模型**」，而**无障碍树与 OCR 融合**才是移动端自动记账的第一优先级路径。本 App 的真实故障也印证了这一点：无障碍树已经正确读到店铺，OCR 却把导航卡片文字（`-新店`、`高速`、`地图`、`去使用`）当成店名/菜品写入流水——这是**通道仲裁与字段级校验缺失**，不是识别模型能力不足。

## 1. 先统一度量口径

| 口径 | 定义 | 为什么必须分开报 |
|---|---|---|
| 字符级 CER | 1 − 编辑距离/标准字符数 | 对「1,000 少一个零」不敏感 |
| 字段级准确率 | 完全正确的关键字段数/总字段数 | 记账真正关心金额、账户、店名、菜品 |
| 单据级自动入账率 | 关键字段全对且放行的单据/总单据 | 决定用户体验，含拒识率 |

样本按「App × 页面 × 金额段 × 明暗主题 × 字号」分层，难例配额 ≥20% 且单独统计；测试集冻结后禁止调参。行业经验：厂商 headline 数字多为自有集成绩，必须用自家 held-back Golden Set（300–1000 张）复核。

## 2. 分层的成熟方法（按收益/成本排序）

### P0 输入与预处理（收益最大，已有 12 倍 CER 实测证据）
- **深色模式反色为白底黑字、弱对比拉伸、小图放大 2–3×、保留无损位图、禁止先转 JPEG**。
- PickText 简体中文评测（PP-OCRv5 mobile，20 张 / 1254 字）：增强开 CER **0.48%**，增强关 **5.98%**；其中阈值下调仅贡献 0.08 个百分点，**增益几乎全部来自像素预处理**。关增强后深色主题恶化到 18.2%、小字 5.8%。
- 入口加质量门禁（拉普拉斯方差模糊度、方向判定），不合格输入不硬塞给模型。

### P0 引擎选型（有公开真机对比）
| 方案 | 真机实测 | 体积/速度 | 适用 |
|---|---|---|---|
| PP-OCRv6 tiny | Pixel 6 96 次调用：标注行 **44/44**（ML Kit 33/44、v5 mobile 43/44） | 权重 ~6 MiB，真页 750ms | Android 中文主力 |
| PP-OCRv5 mobile | 1254 字 CER 0.48% | 权重 ~16 MiB，~2.1s | 高精度备选 |
| ML Kit Chinese bundled | 真实页面 13/20 行完全命中 | APK 增量 ~19 MiB，~521ms | 最小体积/最快兜底 |
| iOS Vision `VNRecognizeTextRequest` | 系统端侧 | 需显式设 `recognitionLanguages` 与 `usesLanguageCorrection` | iOS 首选 |
| Tesseract | 中文复杂背景常 <80% | >50 MiB | 不建议 |

77 记账 / 慧铭记账（同批 19 张真实+合成图、114 次请求）：PP-OCRv6 Tiny 真实支出金额 10/10、订单号 7/7，暖态 464ms vs ML Kit 1140ms；通过裁剪 ONNX Runtime/OpenCV 把独立包从 53.48 MiB 压到 20.44 MiB。

### P0 字段级规则与置信度分流
- 金额格式与数值校验、实付 vs 优惠/券/红包严格区分、明细求和 ≈ 合计、日期合法性、交易号或「支付访问标识 + 金额 + ±5 分钟窗口」去重。
- **双阈值**：高置信自动入库，低置信转本地复核，可把人工量降一个数量级。
- 词典/LM 纠错必须保留原文与置信度，防过度校正把编号、型号、人名改成常见词。
- 分区独立打分择优优于整页投票（避免强区高分补贴弱区错误）。

### P1 无障碍树 + OCR 融合（移动端自动记账第一优先级）
- 覆盖度实测：同一树解析逻辑在 EMUI 12 / HyperOS / ColorOS 14 分别有 12% / 28% / 35% 关键节点不可见；Flutter 常只暴露最外层 `FlutterView`。
- 融合收益：某工程实测纯树 ~60%、纯视觉 ~70%、**树+视觉合并 >90%**；另一案例端到端 62%→98.4%、首帧 210ms 内（方向性证据，非可复现指标）。
- 主流策略：**树优先 + OCR 兜底**（Zowl、慧铭记账五层文本提取）；双通道**坐标空间匹配**互校（最高精度）；有界遍历（节点 ≤200、深度 ≤14、LRU 快照）+ 局部 OCR。
- 关键纪律：安全检查（密码、验证、可编辑输入、历史账单、FLAG_SECURE）必须在截图之前；**不通过先截图再 OCR 去猜未知页面是否支付成功**。

### P1 版面分析与结构化抽取
- 固定版式（支付成功页）优先模板匹配 + 图像分类 + 字段抽取；动态版式（外卖订单页）用 key-value 抽取 + 明细求和核对。
- 学术/工业参考：Screen Parsing（CMU + Apple，UI 元素检测 + 栈解析层级，结构化输出最高 +23%）；ScreenSeg（三星端侧，1080p 约 200ms、精度 ~0.95，已商用）；UIED（梯度二值化 + 连通域 + OCR 层级合并）；LayoutLMv2/v3（文本 + bbox 坐标联合建模，天然适配「标签在上、数值在右」）。
- 模型输出必须是 Schema 约束 JSON：缺失填 null、禁止推测、附 0–1 置信度。

### P2 端侧 VLM 与数据闭环
- 分工共识：OCR 是感知层（检测/识别/版面），VLM 是认知层（语义补全、结构化），生产用混合架构；OCRBench v2 中文子集顶级模型也仅 55%–63.5%，**不能无脑替换传统 OCR**。
- 已落地最小形态：Photo Ledger = PP-OCRv4(ONNX) + Qwen3-0.6B（LiteRT-LM，JSON Schema 约束解码），规则快路径毫秒级出草稿，复杂页降级模型；30 张标注截图回归闸门：实付款 96.7%、日期 100%、类别 100%。
- 端侧可选：MiniCPM-OCR 1.0（1.3B）/ Jev 2B（结果正确性检查）、MiniCPM-V 4.7 1B、Qwen3-VL 2B/4B。代价：视觉 token 生成比同参数文本慢 30%–60%。
- 数据闭环：低置信样本 + 用户纠正回流 → 预标注 + 合成扰动增强 → 按 App/ROM 版本维护回归用例；每次 App 改版都会让树与版式漂移。

## 3. 衡序现状对照与下一步

| 层 | 已具备 | 缺口 / 本次修复 |
|---|---|---|
| 通道仲裁 | 铁律「无障碍树优先，拿不到才 OCR」；焦点窗口优先；前台一致性门禁 | 树侧已确认 ETA 与 OCR 冲突时缺少优先级仲裁；本次改为同单可信 ETA 优先，且允许纠正 2 分钟内 OCR 噪声 |
| 图片文字 | `ImageView`/`SurfaceView` 矩形重叠剔除、营销/味觉口号过滤、菜品 ≤8 字 | 导航/地图卡片文案此前未拦截；本次加 `NON_ORDER_LEXICON` + 首字符合法性校验 + `isOcrNoiseMerchant` |
| 字段校验 | 金额/账户唯一匹配、证据去重、时间窗去重、分类重算 | 缺置信度双阈值与用户纠正回流；建议 P1 建 Golden Set 后落地 |
| 输入预处理 | 保留无损位图、UI 条带剔除 | **尚未做深色反色、弱对比拉伸、2–3× 上采样**——这是行业实测收益最高的一项，建议 P0 优先补 |
| 引擎 | ML Kit Chinese bundled | 可评估 PP-OCRv6 tiny（44/44 vs 33/44），但需权衡包体 +50 MiB，先用 Golden Set 验证净收益再换 |
| 评测闭环 | JVM 单测 + Python 守卫 + 真机 uiautomator/prefs 断言 | 缺 300–1000 张分层 Golden Set、字段级/单据级指标面板与低置信回流 |

**落地优先级（与行业共识一致）**：
1. **P0 补像素预处理**（深色反色 + 弱对比拉伸 + 小图放大 2–3×），端侧零隐私风险、收益最大。
2. **P0 字段级噪声/置信度闸门**持续扩充（本次已补导航卡片类），禁止低质量 OCR 覆盖树侧已确认字段。
3. **P1 建 Golden Set + 回归闸门**（每次改版跑，字段级/单据级分开报，难例 ≥20%）。
4. **P1 评估 PP-OCRv6 tiny** 与「端到端 VLM 仅用于低置信复核」；能规则解决的不上模型，能端侧解决的不上云。

## 4. 关键参考来源

- PP-OCRv6 tiny / ML Kit / v5 mobile 真机对比（96 次调用）：`github.com/linkecoding/wukong/blob/main/docs/ocr-v6-comparison.md`
- PickText 简体中文评测（预处理 12 倍 CER 差距）：`github.com/microsnow/pick-text/blob/main/docs/EVAL-ZH.md`
- 77 记账：PP-OCRv6 Tiny 选型与 19 图 114 次对比、无障碍边界：`github.com/Yinwii/77jizhang`
- 慧铭记账：五层文本提取、OCR 调优、安全检查前置、去重口径：`github.com/fishforks/huiming-ledger/blob/main/.github/REFERENCE.md`
- Photo Ledger：PP-OCRv4 + Qwen3-0.6B Schema 约束解码、30 图回归闸门：`devtrends.site/projects/p-nickzhang-q/photo-ledger`
- Screen Parsing（CMU + Apple）：`cs.cmu.edu/~jbigham/pubs/pdfs/2021/screen-parsing.pdf`；ScreenSeg（Samsung）：`arxiv.org/pdf/2104.08052.pdf`
- Apple Vision `VNRecognizeTextRequest`：`developer.apple.com/cn/documentation/vision/recognizing-text-in-images`
- OCRBench v2 中文子集：`llm-stats.com/benchmarks/ocrbench-v2-(zh)`

> 证据边界：上述准确率多来自开源项目自测与学术论文，缺少头部记账 App / 支付机构的公开数据；树+视觉融合提升数字来自单团队实测，应视为方向性证据。
