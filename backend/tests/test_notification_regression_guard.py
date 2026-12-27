# -*- coding: utf-8 -*-
"""A357 / SC-20261228-NOTIFY-REGRESSION：通知到点投递又被坏掉的回归守卫。

2026-12-28 07:10 用户截图两档「现在」同时出现。真机证据：云端23:32:02/06:32:18已提交；
系统23:33/06:33唤醒精确闹钟并按A354间隔重试至06:39:26；app整夜未入栏，07:09:49解锁窗口
才一次入栏两个与云端id哈希一致的butler_updates。根因窗口=A354把匿名新鲜API第一个200当唯一真相，
额度耗尽/旧边缘200时不再看独立raw；A346直投与三分钟宽限本身仍按时唤醒，不能回退成WorkManager等待。
本守卫锁：认证优先+匿名兼容+raw独立交叉验真、按最新created_at选源、异常回退与有界重试/串行不退化。
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"
GH = (APP / "data/GitHubApi.kt").read_text(encoding="utf-8")
REPO = (APP / "data/NoticeRepository.kt").read_text(encoding="utf-8")
WORKER = (APP / "notify/PollWorker.kt").read_text(encoding="utf-8")
ALARM = (APP / "notify/CloudPollAlarm.kt").read_text(encoding="utf-8")
RECV = (APP / "notify/CloudPollReceiver.kt").read_text(encoding="utf-8")

def _choose(sources):
    """与 readAll 的 maxWithOrNull(compareBy newest then notices.size) 同口径。"""
    return max(sources, key=lambda s: (s["newest"], len(s["notices"]))) if sources else None

def _fresh_ids(sources, shown, now_ms):
    """Pending 消费模型：选中的唯一一份列表再经台账/24h窗口筛，不让旧源遮住新条目。"""
    chosen = _choose(sources)
    if chosen is None:
        return None
    return sorted(n["id"] for n in chosen["notices"] if n["id"] not in shown and n["created"] >= now_ms - 86400000)

def test_a354_regression_is_reproducible_from_cloud_and_device_events():
    """事故行为模型：23:32与06:32已发布，旧源两值都停在last_seen max；直到07:09才由raw补出两条。"""
    old = {"id": "flight-hit-old", "created": 1}
    night = {"id": "flight-hit-233157", "created": 2}
    morning = {"id": "flight-hit-063213", "created": 3}
    shown = {old["id"]}
    now = 3 + 1000
    # 23:33、01:03、06:33..06:39 十次探针：匿名API先返回200旧快照，旧实现从不读已更新的raw。
    stale_auth = {"name": "anon", "newest": old["created"], "notices": [old]}
    old_two_source_bug = lambda first_only, raw: first_only
    assert _fresh_ids([old_two_source_bug(stale_auth, {"name": "raw", "newest": morning["created"], "notices": [old, night, morning]})], shown, now) == []
    # 修复：两个源都验真，raw较新则raw赢，两档都已到期可被同一轮补交。
    fixed = _fresh_ids([stale_auth, {"name": "raw", "newest": morning["created"], "notices": [old, night, morning]}], shown, now)
    assert fixed == ["flight-hit-063213", "flight-hit-233157"], fixed
    # 若新源先回来而raw旧，则新源获胜，不因raw旧值倒退。
    fresh_auth = {"name": "auth", "newest": morning["created"], "notices": [old, night, morning]}
    stale_raw = {"name": "raw", "newest": night["created"], "notices": [old, night]}
    assert _fresh_ids([stale_raw, fresh_auth], shown, now) == fixed

def test_authenticated_fresh_client_uses_local_pat_only_and_never_logs_it():
    authed = GH.split("fun readFreshAuthenticatedTextBlocking", 1)[1].rsplit("    }\n}", 1)[0]
    for frag in ("(repo: String, path: String, token: String): String", "val nonce = System.currentTimeMillis()", "ref=master&_butler_fresh=$nonce", 'header("Authorization", "Bearer $token")', 'header("Accept", "application/vnd.github.raw+json")', "freshClient.newCall(req).execute()", 'throw java.io.IOException("认证新鲜只读失败 HTTP ${resp.code()}")'):
        assert frag in authed, frag
    assert "Log." not in authed and "println" not in authed, "禁止把token或请求头写日志"
    assert "Bearer $token" in REPO or "Bearer " not in REPO, "token只放Authorization头"
    assert "Preferences.getToken(ctx)" in REPO and "GitHubApi.readFreshAuthenticatedTextBlocking(repo, PATH, token)" in REPO
    assert not re.search(r"(?m)^\s*(?:private )?const val .*([Tt]oken|PAT).*=", authed), "禁止硬编码凭据"
    # A354原匿名函数的无token契约仍由旧守卫锁；这里再确认它没被改坏为认证函数。
    anon = GH.split("fun readFreshPublicTextBlocking", 1)[1].split("fun readPublicTextBlocking", 1)[0]
    assert 'header("Authorization"' not in anon and '"Bearer ' not in anon and "freshClient.newCall" in anon

def test_fresh_and_raw_are_independent_and_newest_not_first_returned_wins():
    assert "private data class NoticeSource(val name: String, val notices: List<Notice>, val newest: Long)" in REPO
    assert "parseCreatedAt(it.created_at)" in REPO and "list.maxOfOrNull" in REPO
    assert 'parseSource(if (token.isNotBlank()) "auth" else "anon", freshBody)?.let { sources.add(it) }' in REPO
    assert 'parseSource("raw", rawBody)?.let { sources.add(it) }' in REPO
    assert "val chosen = sources.maxWithOrNull(compareBy<NoticeSource> { it.newest }.thenBy { it.notices.size })!!" in REPO
    assert "return chosen.notices" in REPO
    # raw必须在新鲜源独立try/catch之外仍执行：不能return fresh body、不能把raw仅写在catch里。
    readfn = REPO.split("private suspend fun readAll", 1)[1].split("/**", 1)[0]
    fresh_try = readfn.index("try {")
    raw_try = readfn.index('parseSource("raw", rawBody)')
    assert fresh_try < raw_try and readfn[:raw_try].count("return ") <= 2  # 只允许前置非fresh早返，不允许新鲜200后return
    assert "readFreshAuthenticatedTextBlocking(repo, PATH, token)" in readfn[:raw_try]
    assert "GitHubApi.readPublicTextBlocking(repo, PATH)" in readfn[readfn.index("catch (e: Exception)", fresh_try):raw_try+40]
    assert "if (sources.isEmpty()) throw IllegalStateException" in readfn
    # 故障注入：把仲裁换成firstOrNull，夜间旧anon先返回→必须漏；max最新版必须捞到。
    stale={"name":"anon","newest":100,"notices":[{"id":"old","created":100}]}; new={"name":"auth","newest":200,"notices":[{"id":"new","created":200}]}
    def broken_first_wins(srcs): return srcs[0] if srcs else None
    assert _fresh_ids([broken_first_wins([stale,new])], {"old"}, 1000) == []
    assert _fresh_ids([stale,new], {"old"}, 1000) == ["new"]

def test_failure_fallback_etag_stale_and_malformed_do_not_abort_chain():
    readfn = REPO.split("private suspend fun readAll", 1)[1].split("/**", 1)[0]
    assert readfn.count("catch (e: Exception)") >= 2, "新鲜源与raw任一失败都要各自兜底"
    assert "fresh source unavailable, fallback raw" in readfn and "raw source unavailable" in readfn
    assert "GSON.fromJson<List<Notice>>(body, NOTICE_LIST_TYPE) ?: emptyList()" in REPO
    assert "catch (e: Exception)" in REPO[REPO.index("private fun parseSource"):REPO.index("private suspend fun readAll")], "坏JSON不能中断raw独立验真"
    # 两路都异常才抛→外层deliverOnce armNextRetry再throw→receiver异常回退。空200旧快照不抛，仍靠280s有界链。
    assert "if (sources.isEmpty()) throw IllegalStateException" in readfn
    assert "parseSource" in readfn and "?.let { sources.add(it) }" in readfn
    assert _choose([]) is None, "两源不可用不能伪装成已读空"
    delays = [int(x.strip()) for x in re.search(r"RETRY_DELAY_SEC\s*=\s*intArrayOf\(([^)]+)\)", ALARM).group(1).split(",")]
    assert delays == [15,20,25,30,30,45,60,60,90] and len(delays) == 9, "保留A354先密后疏有界探针"
    assert "hasRetry(next)" in WORKER and "armNextRetry(appContext, slot, attempt)" in WORKER
    assert "PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)" in RECV, "A346直投不得被回退到WorkManager"
    assert "acquire(30_000L)" in RECV and "callTimeout(8, TimeUnit.SECONDS)" in GH and "callTimeout(20, TimeUnit.SECONDS)" in GH

def test_delivery_stays_single_serialized_and_diagnostic_without_sensitive_content():
    assert "private val DELIVERY_LOCK = Mutex()" in WORKER
    locked = WORKER.split("DELIVERY_LOCK.withLock {",1)[1]
    assert locked.index("repo.fetchNew(preferFresh") < locked.index("Notifier.show") < locked.rindex("repo.markProcessed(listOf(n))")
    assert WORKER.count("Notifier.show(") == 1 and REPO.count("return chosen.notices") == 1, "每轮只弹所选一份，防两源重复"
    for frag in ('android.util.Log.i("PollWorker", "poll slot=${slot.ifBlank { "-" }} attempt=$attempt retry=${retryAttempt} fresh=${fresh.size}")', 'android.util.Log.i("PollWorker", "delivered hash=${n.id.hashCode()} slot=${slot.ifBlank { "-" }} attempt=$attempt")', 'android.util.Log.i("NoticeRepository", "read preferFresh=true chosen=${chosen.name} [$summary]")', 'android.util.Log.i("NoticeRepository", "newest source wins chosen=${chosen.name} [$summary]")'):
        assert frag in WORKER or frag in REPO, frag
    logs="\n".join(ln for ln in (REPO+WORKER+GH).splitlines() if "Log." in ln or "println" in ln)
    assert not any(x in logs for x in ("token", "freshBody", "rawBody", "n.body", "n.title")), "诊断日志不得写凭据或通知正文"
    assert "PollWorker.deliverOnce" in RECV and "if (slot.isNotBlank()) runCatching { CloudPollAlarm.cancelConfirmPoll(appContext, slot) }" in WORKER

