# 潜伏 P0：天气报告 `model_mm` 未定义（核实记录）

> 核实时间：2026-11-26
> 发现者：评审 A（架构评审）
> 我逐行核实：**属实**。

## 问题

`backend/scripts/weather/build_report.py`

- 第 558 行：`model_mm = sum(p[9] or 0 for p in pts if p[9] is not None)`
  —— 这行在 `def is_source_conflict(...)` 函数**内部**，`model_mm` 是局部变量。
- 第 1418 行：`f'而 6 个全球模式合计只有 {model_mm:.1f} mm。'`
  —— 这行在 `def build_html(...)` 函数**内部**的 `if conflict:` 分支里。
- 核实脚本结果：`build_html` 函数体内 `model_mm` 出现 1 次（仅引用），定义处 **0 次**。

## 触发条件与后果

`conflict = is_source_conflict(cma, pts, ...)` 返回 True 时（中央气象台台站报雨、但 6 个全球模式合计降水 < 2.0mm 且模式数 ≤ 1），`build_html()` 走到 `if conflict:` 分支，立即抛 `NameError: name 'model_mm' is not defined`。

后果：
- 当天天气报告生成失败，无 HTML 产物；
- `weather_plan.json` 也可能因主流程中断而缺失；
- APP 端读到旧产物或空白，用户看到"数据没更新"；
- 因为 40 个守卫测试都是源码文本扫描 + 纯函数造数据，从不覆盖 `conflict=True` 的 `build_html` 路径，**CI 全绿也发现不了**。

用户这几天没触发，只是因为离线缓存的 11-26 数据恰好非 conflict。这是随时会爆的雷。

## 修复方向（审稿阶段，不改代码）

把 `model_mm` 的计算从 `is_source_conflict()` 里提出来，改为：
- 方案一：在 `build_html()` 的 `if conflict:` 分支内重新计算 `model_mm = sum(p[9] or 0 for p in pts if p[9] is not None)`；
- 方案二（更干净）：让 `is_source_conflict()` 返回一个 `(bool, model_mm)` 二元组，调用处解构。

推荐**方案一**：改动最小、无调用方签名变化、风险最低。

## 配套守卫

新增 `backend/tests/test_weather_conflict.py`：
- 构造 `conflict=True` 的最小数据集（台站报雨 + 模式降水 0）；
- 调用 `build_html()`，断言不抛异常、输出 HTML 含"源分歧"字样；
- 断言输出中不再出现 `{model_mm}` 字面量。

## 顺带核实的小 bug

`weather/build_report.py` 约第 1612 行：
```python
"reason": ("有降水或湿度偏高" if adv["vents"] is None else ""),
```
`adv["vents"]` 是 list，永远不为 `None`，所以 reason 永远是空串。应改为 `if not adv["vents"]`。影响：开窗窗口不可用时，用户看不到原因说明。
