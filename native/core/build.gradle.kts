plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
    `java-test-fixtures`
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

sourceSets.test {
    resources.srcDir("../../app/test")
    resources.include("*.json")
}

dependencies {
    api(libs.kotlinx.serialization)
    api(libs.kotlinx.coroutines)
    api(project(":wire"))
    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
}
