import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// 签名口令绝不入库：CI 从 GitHub Actions Secrets 注入，本地从未跟踪的 signing.properties 读取。
val localSigning = Properties().apply {
    val f = file("signing.properties")
    if (f.exists()) f.inputStream().use { this.load(it) }
}
fun signingValue(envName: String, propName: String): String =
    System.getenv(envName)?.takeIf { it.isNotBlank() } ?: localSigning.getProperty(propName, "")

android {
    namespace = "com.example.butler"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.example.butler"
        minSdk = 24
        targetSdk = 35
        versionCode = 247
        versionName = "0.5.26"
        // 离线中文 OCR 原生库按 ABI 打包；本项目真机为 arm64，只保留 arm64-v8a，避免 APK 多出 28MB 无用 ABI。
        ndk { abiFilters += "arm64-v8a" }
        // GitHub 只读 token 与仓库，构建时由 CI 从 Secret 注入；默认空，APP 内可手动配置
        buildConfigField("String", "GITHUB_TOKEN", "\"${project.findProperty("githubToken") ?: ""}\"")
        buildConfigField("String", "GITHUB_REPO", "\"${project.findProperty("githubRepo") ?: "IUA970710/my-butler"}\"")
        // Gitee 国内下载源（A19/B10）：私有仓库仅存 APK，token 走 Secret 构建注入，绝不硬编码。
        // 实测单连接 1.4MB/s（11MB 包 7.8 秒），远快于 GitHub 8 段并发 43 秒；失败自动回退 GitHub。
        buildConfigField("String", "GITEE_TOKEN", "\"${project.findProperty("giteeToken") ?: ""}\"")
        buildConfigField("String", "GITEE_REPO", "\"${project.findProperty("giteeRepo") ?: "iua970710/haodong-apk"}\"")
    }
    // 固定签名：CI 每次全新 runner 默认 debug.keystore 随机生成，导致 v2→v3 覆盖安装报
    // "与已安装应用签名不同"（2026-11-27 自更新事故）。用仓库内固定 keystore 签所有 debug 包，
    // 从此每次构建签名一致，APP 内更新可无缝覆盖。密码仅用于本地私有仓库的 debug 签名。
    signingConfigs {
        getByName("debug") {
            // keystore 本身也不再入库：CI 由 HAODONG_KEYSTORE_B64 还原；本地保留原文件避免换签名。
            storeFile = file(System.getenv("HAODONG_KEYSTORE_PATH")?.takeIf { it.isNotBlank() }
                ?: "haodong-signing.p12")
            storePassword = signingValue("HAODONG_STORE_PASSWORD", "storePassword")
            keyAlias = "haodong"
            keyPassword = signingValue("HAODONG_KEY_PASSWORD", "keyPassword")
            storeType = "PKCS12"
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.15"
    }
    kotlinOptions { jvmTarget = "17" }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        // Robolectric 截图需要合并后的 manifest 才能解析 ComponentActivity。
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            // Roborazzi 通过系统属性切换 record/verify，CI 与本地同一套命令。
            (it as org.gradle.api.tasks.testing.Test).systemProperty(
                "roborazzi.test.record", project.findProperty("roborazzi.test.record")?.toString() ?: "false")
            (it as org.gradle.api.tasks.testing.Test).systemProperty(
                "roborazzi.test.verify", project.findProperty("roborazzi.test.verify")?.toString() ?: "false")
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.4")
    implementation("androidx.lifecycle:lifecycle-process:2.8.4")
    // 手势投送独立模块：CameraX 前置分析 + MediaPipe HandLandmarker（模型随 assets 打包）
    implementation("androidx.camera:camera-core:1.3.4")
    implementation("androidx.camera:camera-camera2:1.3.4")
    implementation("androidx.camera:camera-lifecycle:1.3.4")
    implementation("com.google.mediapipe:tasks-vision:0.10.21")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation(platform("androidx.compose:compose-bom:2024.09.02"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
    implementation("com.squareup.retrofit2:retrofit:2.11.0")
    implementation("com.squareup.retrofit2:converter-gson:2.11.0")
    implementation("androidx.webkit:webkit:1.11.0")
    // 自绘页面（Taro Canvas/View）无无障碍文本时的本机离线 OCR：中文模型随 APK 捆绑，不依赖 GMS/网络。
    implementation("com.google.mlkit:text-recognition-chinese:16.0.1")
    debugImplementation("androidx.compose.ui:ui-tooling")

    // A152 截图测试（预览由代码渲染，根治手绘预览≠实机）。
    // Roborazzi 1.30.0 = Kotlin 1.9.22（兼容本项目 1.9.25）；Robolectric 4.14.1 首个支持 SDK 35。
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.30.0")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.30.0")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
