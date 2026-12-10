import java.io.File

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

fun localEnv(): Map<String, String> {
    val base = System.getenv("XDG_CONFIG_HOME") ?: (System.getProperty("user.home") + "/.config")
    val file = File(base, "diablo/local.env")
    if (!file.exists()) return emptyMap()
    val line = Regex("""^(?:export\s+)?([A-Z0-9_]+)\s*=\s*(.*)$""")
    return file.readLines().mapNotNull { raw ->
        line.find(raw.trim())?.let { m -> m.groupValues[1] to m.groupValues[2].trim('"', '\'') }
    }.toMap()
}

val env = localEnv()
fun pick(key: String, fallback: String) =
    (System.getenv(key)?.ifBlank { null } ?: env[key]?.ifBlank { null } ?: fallback).trimEnd('/')

val hubs = listOf(pick("DIABLO_HUB_URL", ""), pick("DIABLO_STANDBY_URL", "")).filter { it.isNotEmpty() }

android {
    namespace = "com.marcusrosado.diablo.watch"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.marcusrosado.diablo.next"
        minSdk = 30
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "HUBS", "\"" + hubs.joinToString(",") + "\"")
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material.icons.core)
    implementation(libs.wear.compose.material3)
    implementation(libs.wear.compose.foundation)
    implementation(libs.wear.compose.navigation)
    implementation(libs.wear)
    implementation(libs.wear.input)
    implementation(libs.wear.tiles)
    implementation(libs.wear.protolayout)
    implementation(libs.wear.protolayout.material3)
    implementation(libs.wear.complications)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.coroutines.guava)
    testImplementation(libs.junit)
    testImplementation(libs.json)
}
