import java.io.File

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

fun localEnv(): Map<String, String> {
    val base = System.getenv("XDG_CONFIG_HOME") ?: (System.getProperty("user.home") + "/.config")
    val file = System.getenv("DIABLO_LOCAL_ENV")?.ifBlank { null }?.let { File(it) } ?: File(base, "diablo/local.env")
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

val faces = layout.buildDirectory.dir("generated/faces").get().asFile
copy {
    from(rootProject.file("../assets/faces")) {
        include("horns/*.png", "eyes/**/*.png", "mouths/**/*.png", "asleep/*.png")
    }
    into(File(faces, "faces"))
}

val wire = rootProject.file("../app/modules/diablo-wire/android")

val signingStore = pick("DIABLO_WATCH_KEYSTORE", "").ifEmpty { null }?.let { File(if (it.startsWith("~/")) System.getProperty("user.home") + it.drop(1) else it) }?.takeIf { it.exists() }

android {
    namespace = "com.marcusrosado.diablo.watch"
    compileSdk = 37

    defaultConfig {
        applicationId = pick("DIABLO_APP_ID", "com.marcusrosado.diablo.next")
        minSdk = 30
        targetSdk = 36
        versionCode = 3
        versionName = "0.3.0"
        buildConfigField("String", "HUBS", "\"" + hubs.joinToString(",") + "\"")
    }

    signingConfigs {
        if (signingStore != null) {
            create("phone") {
                storeFile = signingStore
                storePassword = pick("DIABLO_WATCH_KEYSTORE_PASSWORD", "android")
                keyAlias = pick("DIABLO_WATCH_KEY_ALIAS", "androiddebugkey")
                keyPassword = pick("DIABLO_WATCH_KEY_PASSWORD", "android")
            }
        }
    }

    buildTypes {
        debug {
            if (signingStore != null) signingConfig = signingConfigs.getByName("phone")
        }
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.getByName(if (signingStore != null) "phone" else "debug")
        }
    }
    sourceSets {
        getByName("main") {
            assets.directories.add(faces.path)
            kotlin.directories.add(File(wire, "src/main/java").path)
        }
        getByName("test").kotlin.directories.add(File(wire, "src/test/java").path)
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
    implementation(libs.play.services.wearable)
    implementation(libs.okhttp)
    testImplementation(libs.junit)
    testImplementation(libs.json)
}
