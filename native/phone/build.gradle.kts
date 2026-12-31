plugins {
    alias(libs.plugins.android.library)
}

val shared = rootProject.file("../app/modules/diablo-phone/android")

android {
    namespace = "com.marcusrosado.diablo.phone"
    compileSdk = 37
    defaultConfig {
        minSdk = 30
    }
    sourceSets {
        getByName("main") {
            kotlin.directories.add(File(shared, "src/main/java").path)
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
    exclude("**/DiabloPhoneModule.kt", "**/WatchPairService.kt")
}

dependencies {
    implementation(project(":core"))
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.work)
    implementation(libs.kotlinx.coroutines.android)
}
