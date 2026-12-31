# A378 P4：iGPSPORT 导出的 FIT 文件只读导入（未发布）

## 本轮范围
用户已明确指路并授权从真机 iGPSPORT 导出 .FIT，且已取回私有原始文件作本机验证证据。本轮实现的是**用户主动选文件导入骑行汇总**；不是 App 自动采集、不是后台同步、不是新的真机验收。线上装机仍是 v274/0.5.53，本轮全部只在本机分支，未提交发布单。

## 用户路径与真实接线
- 真实训练页手动骑行区域新增“从iGPSPORT导出的FIT文件导入（只读汇总，不自动同步）”。只有用户点击才拉起系统 `ACTION_OPEN_DOCUMENT`，类型 `*/*`（FIT 无统一 MIME，最终按文件结构校验）。
- `WorkoutPlanScreen` 在 IO 线程通过 ContentResolver 输入流有界读取，上限 4 MiB；不请求持久 URI 权限、不写回原文件、不需要广泛共享存储权限。Robolectric 真点击验证拉起选择器且尚未选择/取消时不写日志。
- 成功后只显示骑行开始时间、时长、距离、总热量及来源边界；按持久录入日期归入对应训练日。没有自动读取第三方 App 页面、账号、私有数据库、传感器或手机 Download 目录。

## 解析器契约（FitCyclingImporter，纯 Kotlin/JVM）
- 检查 `.FIT` 头、头/内容长度、最大字节数、头 CRC 与尾 CRC（初值0/反射多项式0xA001）。仅做损坏检测，**不是数字签名或来源真实性认证**；格式有效且 CRC 正确的伪造文件仍可能通过，其数值只标设备上报。
- 解析定义消息与数据消息（仅小端字段架构）；本版明确拒绝大端、多 session、无开始时间、非骑行 sport 枚举、未来开始时刻、零/超 1440 分钟、距离超 1000 km 或热量超范围，不截断猜测、不把未知写零。
- 只采信 FIT session/18：开始时间字段2（UTC 转换到当前本地时区用于显示/ID）、sport字段5必须为骑行2、total_timer_time字段8→分钟、total_distance字段9→公里、total_calories字段11→设备上报 kcal（无效/0则未知 null）。不使用 MET、体重、BMR 或任何自算公式。
- **不保存原始轨迹或逐点心率/踏频/温度**。文件仅由系统选择器临时读取到内存；原始坐标、逐点样本、设备序列号不写入健康账本、日志、测试 fixture 或文档。真实 FIT 只存在用户手机与工程外私有本机目录。

## 存储/来源/幂等
- 新增 `HealthStore.importDeviceCyclingLogChecked`：固定来源 `IGPSPORT_FIT`、骑行类型、0组0次无负重，校验 ID/范围/本地日期与开始时刻一致。锁内读改写，只压自己 KEY_WORKOUT_LOGS，不触碰其它健康数据或财务。
- ID=`igpsport-fit-<本地录入日期>-<原文件 SHA-256 前16位hex>`。相同字节稳定ID，重导幂等不增行；已有相同ID时直接返回成功，即使输入字段不同也不覆盖旧行。64位截断哈希有理论碰撞可能，碰撞时宁可跳过也不覆盖。
- 满2000条返回 LIMIT_REACHED，失败不写半行。缺少热量/距离可存 null，不造 0；合法零值热量按未知。
- `DailyEnergyRules.sourceKind("IGPSPORT_FIT")=REPORTED_DEVICE`，每日总账只当已记录设备上报，不当本应用估算或用户手填；分组识别持久日期避免单纯依赖聊天时区回算。
- 已提供仅限导入记录的误录移除：`removeImportedCyclingLogChecked`严格核验来源ID/唯一匹配/`IGPSPORT_FIT`+骑行类型后才在锁内移除单行并commit；旧“撤销手动骑行”仍不能删导入，导入移除也不能删计划/手动/其它导入/不存在ID。旧API/旧确认表未改。
- 导入卡提供“移除这条导入骑行记录”与独立确认/取消表，明确只删本机健康账本汇总，**不删除或修改手机里的原FIT文件**，不影响财务等其它数据；移除后再次主动选择同一文件可重新导入。取消/失败不删不改。

## 实测证据（不泄露原始测量/轨迹/序列号）
- 私有授权 FIT（37900字节，已有证据文件）用最终解析器做本机临时冒烟：CRC/汇总解析成功，严格只接受骑行2、生成本地日期加16hex的导入ID。结果只输出布尔/长度，临时测试含私有绝对路径，跑完已删除，不入库。
- `FitCyclingImporterTest` 3项合成行为：有效骑行单位/稳定哈希与本地日期、CRC/头/截断/尾附加/空/超限拒绝、非骑行/未来/零时长/超1440/多session/超1000距离拒绝。
- `ManualCyclingLogTest` 扩展FIT导入用例：非法来源/格式/ID日期/未来/组次拒绝且原账不动；合法导入来源设备上报、同ID重导不改值、原计划保留、旧手动撤销不能删导入、未知热量保持null；导入专用移除拒绝计划/手动/不存在/非法ID、只删一条保留其它、原账字节不变、重复移除失败、删后同文件可重导。
- `WorkoutPlanUiTest` 新增2项：①真实点击系统选取器且未选择不写账；②导入卡显示来源/单位/原FIT不动说明，点移除弹出独立确认，取消不删，确认后仅删本机一条并显示原文件未改，随后存储可重新导入。为支持 `ActivityResultRegistryOwner`，测试宿主改 `createAndroidComposeRule<ComponentActivity>` 并显式注入真实Activity注册表，旧8项UI断言未改全部通过。
- 本轮最终健康域定向 **178 tests / failures0 / errors0 / skipped0**（30个测试类XML）；原七组守卫29 passed + 新 `test_health_fit_import_guard.py` 4 passed = **33 passed**。
- 追加误录移除后复验：强制全量 `./gradlew testDebugUnitTest --rerun-tasks` **500 tests / failures0 / errors0 / skipped0（59类）**；完整 `tools/preflight_ci.py` **ALL PASS（363 passed）**。仍未运行 release/新APK安装；不将 JVM/Robolectric 通过写成真机验收。

## 仍未验证 / 不支持
- 新APK真机：主界面点入口→真实 DocumentsUI选择→授权回调→后台读→落库→重新进入显示→移除确认→原应用Download里的授权FIT仍存在→重导、拒绝损坏文件、取消/权限拒绝、4MiB大文件内存/耗时、MIUI文件提供器差异、进程被杀恢复等均未在新装APK实测。
- 不解析 GPX/TCX，不导入逐点样本，不展示地图/心率曲线，不支持多session/大端/池化或开发字段的业务语义；未知字段仅按长度跳过。非所有有效FIT文件都能导入，错误文本明确拒绝。
- iGPSPORT/小米运动健康自动采集仍未实现；“骑/手环”入口继续规划中灰显。没有未经授权修改第三方设置、账号、记录或同步行为。