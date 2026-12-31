plugins {
    alias(libs.plugins.kotlin.jvm)
}

val shared = rootProject.file("../app/modules/diablo-wire/android")

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

sourceSets {
    main { kotlin.srcDir(File(shared, "src/main/java")) }
    test { kotlin.srcDir(File(shared, "src/test/java")) }
}

dependencies {
    api(libs.okhttp)
    testImplementation(libs.junit)
}
