package com.example.butler.health

import android.Manifest
import android.app.Application
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.testing.WorkManagerTestInitHelper
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * 补剂「实际到手」周期检查的排程接线：用户开启补剂提醒即排程、关闭即取消。
 * 只验证本机调度状态，不断言系统何时执行（周期调度本就是 best-effort）。
 */
@RunWith(RobolectricTestRunner::class) @Config(sdk = [35])
class SupplementDeliveryWorkerSyncTest {
    private val app get() = ApplicationProvider.getApplicationContext<Context>()

    @Before fun reset() {
        WorkManagerTestInitHelper.initializeTestWorkManager(app)
        app.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit()
        shadowOf(app as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
    }

    private fun infos(): List<WorkInfo> = WorkManager.getInstance(app).getWorkInfosForUniqueWork(SupplementDeliveryWorker.WORK_NAME).get()

    @Test fun enablingSupplementReminderSchedulesActualDeliveryCheckAndDisablingCancelsIt() {
        assertEquals(HealthWriteResult.OK, HealthStore.setSupplementReminderEnabled(app, true))
        assertTrue("开启补剂提醒后应排程实际到手周期检查", SupplementDeliveryWorker.sync(app))
        assertTrue("应存在一条实际到手周期任务", infos().any { it.state == WorkInfo.State.ENQUEUED })
        assertEquals(HealthWriteResult.OK, HealthStore.setSupplementReminderEnabled(app, false))
        assertTrue("关闭补剂提醒后应取消实际到手周期检查", SupplementDeliveryWorker.sync(app))
        assertTrue("取消后不应再有排队中的实际到手周期任务", infos().none { it.state == WorkInfo.State.ENQUEUED })
    }
}
