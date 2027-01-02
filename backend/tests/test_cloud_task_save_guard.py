# -*- coding: utf-8 -*-
"""守卫：云端任务删除失败必须可见真实原因（2026-11-27 事故）。

事故：用户网络正常，删除云端任务却报"删除失败，请检查网络后重试"。
根因：CloudTaskStore.save() 把 401/409/超时一律吞成 false，UI 只显示误导文案。
修复：3 次重试+最新 sha+真实错误写入 Preferences，UI 显示具体原因。
"""
from _screens_src import screens_src
from pathlib import Path
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def test_save_has_retry_and_diagnostics():
    src = (SRC / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
    assert "for (attempt in 0 until 3)" in src, "必须有 3 次重试"
    assert "setLastCloudSaveError" in src, "必须记录真实错误原因"
    assert "code != 409 && code != 429" in src, "只对可重试错误重试，其他立即返回"
    assert "resp.errorBody()?.string()" in src, "必须记录服务端错误体"
    # 每次重试都重新 getContent 拿最新 sha（代码结构保证）
    assert src.index("getContent(") < src.index("putContent("), "必须先 GET 拿 sha 再 PUT"


def test_prefs_error_accessor():
    src = (SRC / "data" / "Preferences.kt").read_text(encoding="utf-8")
    assert "KEY_LAST_CLOUD_SAVE_ERROR" in src
    assert "fun getLastCloudSaveError" in src and "fun setLastCloudSaveError" in src


def test_ui_shows_real_reason():
    src = _app_src_mod.read("presentation/app/AppRootController.kt")
    assert "请检查网络后重试" not in src, "禁止误导性网络文案"
    assert 'if (ok) "云端任务已删除" else "删除失败：$reason"' in src, "删除失败必须显示真实原因"


def test_sha_is_nullable_and_never_put_into_body_as_null():
    """A38（2026-11-29 删除任务失败根治）：云端缺 sha 时 Gson 反射塞 null 进
    非空 String，再放进 Map<String,Any> 抛 IllegalArgumentException。
    修法：sha 声明可空 + 写入前判空，缺 sha 记录明确错误并重试，绝不塞 null。"""
    api = (SRC / "data" / "GitHubApi.kt").read_text(encoding="utf-8")
    assert "val sha: String?," in api, "GithubContent.sha 必须可空（云端可能缺字段）"
    assert "A38" in api, "必须标注 A38 依据"

    store = (SRC / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
    assert "val sha = existing.sha" in store, "必须先取 sha 到局部变量"
    assert 'sha.isNullOrBlank()' in store, "缺 sha 必须判空，不许直接 put"
    assert "云端未返回文件 sha" in store, "缺 sha 必须写真实原因到 Preferences"
    # 关键：body 里 put 的必须是判空后的局部变量 sha，不是 existing.sha（可能 null）
    assert '"sha" to existing.sha' not in store, "禁止把可能 null 的 existing.sha 直接放进 body"
    assert 'addProperty("sha", sha)' in store, "body 的 sha 必须用判空后的局部变量"


def test_put_body_is_jsonobject_not_generic_map():
    """A39（2026-11-29 删除失败真根因）：Kotlin Map 协变 → JVM 签名带 `? extends`
    通配符，Retrofit 2.11 构造请求即抛
    `IllegalArgumentException: Parameter type must not include a type variable or wildcard`，
    APP 请求根本发不出去（截图 Toast: 删除失败 IllegalArgumentException: Par...）。
    Python 用同 token GET/PUT 成功证明服务端/网络/sha 全无问题。
    修法：@Body 用 JsonObject（具体类无通配符），两处调用点同步构造 JsonObject。"""
    api = (SRC / "data" / "GitHubApi.kt").read_text(encoding="utf-8")
    assert "A39" in api, "接口必须标注 A39 依据"
    assert "@Body body: JsonObject" in api, "putContent 的 @Body 必须是 JsonObject"
    assert "@Body body: Map" not in api, "禁止 @Body 用泛型 Map（通配符签名会抛异常）"
    assert "import com.google.gson.JsonObject" in api


def test_put_response_is_lenient_jsonobject():
    """A43（2026-11-29 保存假失败/删除失败真根因）：PUT 返回体必须宽松。

    GitHub PUT 成功响应里 content 可能为 null；用 Response<GithubContent> 时
    Gson 强解析非空 String 抛 JsonSyntaxException → 写入成功却被判失败：
    新增弹「保存失败 HTTP 409」、删除弹「删除失败 JsonSyntaxException」并回滚。
    调用方只读 isSuccessful/errorBody，改 Response<JsonObject> 不丢信息。
    """
    api = (SRC / "data" / "GitHubApi.kt").read_text(encoding="utf-8")
    assert "): Response<JsonObject>" in api, \
        "putContent 返回体必须是 Response<JsonObject>（宽松），禁止 Response<GithubContent>"
    # getContent 仍需 GithubContent（读取文件正文），不要误改
    assert "): GithubContent" in api, "getContent 仍须返回 GithubContent（要读 content 正文）"
    assert "A43" in api, "必须标注 A43 依据"
    # 只查真正的函数返回签名行（注释里允许提及旧类型作说明）
    sig_lines = [ln for ln in api.splitlines()
                 if "suspend fun" in ln and "Response<" in ln]
    assert all("Response<JsonObject>" in ln for ln in sig_lines), \
        "所有写接口返回体必须是宽松 Response<JsonObject>"
    # 调用方只用 isSuccessful/errorBody，不得读 PUT 返回体正文
    for name in ("CloudTaskStore.kt", "CloudSync.kt"):
        src = (SRC / "data" / name).read_text(encoding="utf-8")
        if "putContent(" in src:
            tail = src[src.index("putContent("):src.index("putContent(") + 300]
            assert "resp.content" not in tail and "resp.body()" not in tail, \
                "%s 不得读取 PUT 返回体正文" % name

    for name in ("CloudTaskStore.kt", "CloudSync.kt"):
        src = (SRC / "data" / name).read_text(encoding="utf-8")
        assert "JsonObject().apply" in src, "%s 必须用 JsonObject 构造 body" % name
        assert "mutableMapOf<String, Any>" not in src, "%s 禁止 Map<String,Any> 作 body" % name


def test_optional_window_fields_null_safe():
    """A85（2026-12-01 P0）：Gson 反序列化云端去程任务（JSON 无 window_*）时
    会把字段填 null。非空 String + isNotBlank() 抛
    "NullPointerException: Parameter specified as non-null is null"，
    用户实测保存/删除返程任务全部失败、删除后任务复活。
    修法：字段可空 + load 归一化 + save/UI 一律安全调用。"""
    src = (SRC / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
    assert 'val windowStart: String? = null' in src, "windowStart 必须可空（Gson 对缺字段填 null）"
    assert 'val windowEnd: String? = null' in src, "windowEnd 必须可空"
    # A90：load() 由「Gson 反射 + copy() 归一化」升级为「逐字段 JsonObject 安全读取」。
    # 旧做法的 copy() 会对云端缺失的 kind/notify_level 非空字段重新触发构造函数 null 检查 →
    # NPE 被吞成空列表 → UI 永远「读取失败」。新做法必须给每个字段默认值，绝不构造 null 非空参数。
    assert "gson.fromJson(it, CloudTask::class.java)" not in src, \
        "A90：禁止 Gson 反射构造 CloudTask（缺字段填 null，copy() 必 NPE）"
    assert ".copy(windowStart" not in src, "A90：禁止用 copy() 重新触发构造函数 null 检查"
    assert 'fun s(key: String, def: String = ""): String' in src, "A90：字符串字段必须有默认值读取器"
    assert 'windowStart = s("window_start")' in src, "A90：window_start 必须逐字段安全读取"
    assert 'kind = s("kind", "script")' in src, "A90：云端缺失的 kind 必须有默认值"
    assert 'notifyLevel = s("notify_level", "all")' in src, "A90：云端缺失的 notify_level 必须有默认值"
    assert "!t.windowStart.isNullOrBlank()" in src, "save() 不得对可空字段直接 isNotBlank()"
    assert "!t.windowEnd.isNullOrBlank()" in src, "save() 不得对可空字段直接 isNotBlank()"
    assert "A85" in src and "A90" in src, "必须标注 A85/A90 依据"

    scr = screens_src()
    scr = _app_src_mod.ui_all("ui/ScreensCloud.kt")
    assert "editing?.windowStart?.takeIf" in scr, "编辑页必须可空安全读 windowStart"
    assert "editing.windowStart.orEmpty()" in scr, "编辑页 copy 必须 orEmpty() 兜底"
    assert "A85" in scr, "编辑页必须标注 A85 依据"


def test_kotlin_braces_balanced_after_a85_edit():
    """A85 事故补丁：编辑 save() 时误插 3 个多余 }，本地 Python 守卫全绿但 CI
    Kotlin 编译失败（v40 首构建 46641245997）。守卫补一条轻量括号平衡检查，
    让这类结构性错误在本地就被拦住（不等 5 分钟 CI 编译）。"""
    import re
    src = (SRC / "data" / "CloudTaskStore.kt").read_text(encoding="utf-8")
    code = "\n".join(
        re.sub(r'"(?:[^"\\]|\\.)*"', '""', ln.split("//")[0])
        for ln in src.splitlines())
    for left, right in (("{", "}"), ("(", ")"), ("[", "]")):
        assert code.count(left) == code.count(right), \
            "CloudTaskStore.kt %s%s 括号不平衡（%d/%d）——CI 会编译失败" % (
                left, right, code.count(left), code.count(right))
