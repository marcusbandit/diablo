import java.io.File

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

fun env(name: String, fallback: String) = System.getenv(name)?.ifBlank { null } ?: fallback

val machineKey = File(env("DIABLO_DEBUG_KEYSTORE", System.getProperty("user.home") + "/.android/debug.keystore"))

abstract class IconResources @Inject constructor(private val files: FileSystemOperations) : DefaultTask() {
    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val images: DirectoryProperty

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @TaskAction
    fun copy() {
        files.sync {
            into(out)
            from(images) {
                include("adaptive-*.png")
                into("drawable-nodpi")
                rename { it.replace('-', '_') }
            }
        }
    }
}

android {
    namespace = "com.marcusrosado.diablo.app"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.marcusrosado.diablo.droid"
        minSdk = 30
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        ndk {
            abiFilters += env("DIABLO_ARCHS", "arm64-v8a,x86_64").split(",")
        }
    }

    signingConfigs {
        if (machineKey.exists()) {
            create("machine") {
                storeFile = machineKey
                storePassword = env("DIABLO_KEYSTORE_PASSWORD", "android")
                keyAlias = env("DIABLO_KEY_ALIAS", "androiddebugkey")
                keyPassword = env("DIABLO_KEY_PASSWORD", "android")
            }
        }
    }

    buildTypes {
        debug {
            signingConfigs.findByName("machine")?.let { signingConfig = it }
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("machine") ?: signingConfigs.getByName("debug")
        }
    }

    packaging {
        jniLibs.excludes += "**/libonnxruntime*.so"
        resources.excludes += setOf("META-INF/versions/**", "META-INF/*.kotlin_module", "DebugProbesKt.bin")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
    }
    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            all {
                it.maxHeapSize = "1536m"
                it.maxParallelForks = 2
                it.systemProperty("user.timezone", "GMT+01:00")
                it.systemProperty("robolectric.graphicsMode", "NATIVE")
                it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
                it.systemProperty("diablo.shots", System.getenv("DIABLO_SHOTS").orEmpty())
                it.systemProperty("roborazzi.test.record", (System.getenv("DIABLO_SHOTS") != null).toString())
                it.inputs.property("shots", System.getenv("DIABLO_SHOTS").orEmpty())
            }
        }
    }
}

androidComponents {
    onVariants { variant ->
        val task = tasks.register<IconResources>("iconResources${variant.name.replaceFirstChar { it.uppercase() }}") {
            images.set(rootProject.file("../app/assets/images"))
        }
        variant.sources.res?.addGeneratedSourceDirectory(task, IconResources::out)
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        optIn.addAll("androidx.compose.foundation.ExperimentalFoundationApi", "androidx.compose.material3.ExperimentalMaterial3Api", "androidx.compose.material3.ExperimentalMaterial3ExpressiveApi", "androidx.compose.foundation.layout.ExperimentalLayoutApi")
    }
}

dependencies {
    implementation(project(":core"))
    implementation(project(":assist"))
    implementation(project(":phone"))
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.process)
    implementation(libs.androidx.window)
    implementation(libs.androidx.work)
    implementation(libs.androidx.camera.core)
    implementation(libs.androidx.camera.camera2)
    implementation(libs.androidx.camera.lifecycle)
    implementation(libs.androidx.camera.compose)
    implementation(libs.mlkit.barcode)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.foundation)
    implementation(libs.compose.animation)
    implementation(libs.compose.material3)
    implementation(libs.kotlinx.coroutines.android)
    testImplementation(testFixtures(project(":core")))
    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.robolectric)
    testImplementation(libs.roborazzi)
    testImplementation(libs.roborazzi.compose)
    testImplementation(platform(libs.compose.bom))
    testImplementation(libs.compose.ui.test)
    debugImplementation(libs.compose.ui.test.manifest)
}
