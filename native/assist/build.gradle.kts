plugins {
    alias(libs.plugins.android.library)
}

val shared = rootProject.file("../app/modules/diablo-assist/android")

abstract class FaceResources @Inject constructor(private val files: FileSystemOperations) : DefaultTask() {
    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val faces: DirectoryProperty

    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val fonts: DirectoryProperty

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @TaskAction
    fun copy() {
        val root = faces.get().asFile
        files.sync {
            into(out)
            from(File(root, "horns")) {
                include("*.png")
                into("drawable-nodpi")
                rename { "diablo_horns_$it" }
            }
            for ((part, short) in listOf("eyes" to "eyes", "mouths" to "mouth")) {
                for (look in File(root, part).listFiles { f -> f.isDirectory }.orEmpty().sorted()) {
                    from(look) {
                        include("*.png")
                        into("drawable-nodpi")
                        rename { "diablo_${short}_${look.name.replace('-', '_')}_$it" }
                    }
                }
            }
            from(File(root, "asleep")) {
                include("*.png")
                into("drawable-nodpi")
                rename { "diablo_face_asleep_$it" }
            }
            for (who in listOf("diablo", "milim")) {
                val head = File(root, who)
                for (part in head.listFiles { f -> f.isDirectory }.orEmpty().sorted()) {
                    from(part) {
                        include("*.png")
                        into("drawable-nodpi")
                        rename { "diablo_head_${who}_${part.name}_${it.replace('-', '_')}" }
                    }
                }
                from(head) {
                    include("*.png")
                    into("drawable-nodpi")
                    rename { "diablo_head_${who}_$it" }
                }
                from(head) {
                    include("faces.json", "moments.json")
                    into("raw")
                    rename { "diablo_head_${who}_$it" }
                }
            }
            from(fonts) {
                include("BricolageGrotesque-*.ttf")
                into("font")
                rename { "diablo_bricolage_" + it.removePrefix("BricolageGrotesque-").lowercase() }
            }
        }
    }
}

android {
    namespace = "com.marcusrosado.diablo.assist"
    compileSdk = 37
    defaultConfig {
        minSdk = 30
        consumerProguardFiles("consumer-rules.pro")
    }
    sourceSets {
        getByName("main") {
            kotlin.directories.addAll(listOf(File(shared, "src/main/java").path, File(shared, "src/face/java").path))
            res.directories.add(File(shared, "src/main/res").path)
        }
        getByName("test") {
            kotlin.directories.add(File(shared, "src/test/java").path)
            resources.directories.add(File(shared, "src/test/resources").path)
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

androidComponents {
    onVariants { variant ->
        val name = variant.name.replaceFirstChar { it.uppercase() }
        val task = tasks.register<FaceResources>("faceResources$name") {
            faces.set(rootProject.file("../assets/faces"))
            fonts.set(rootProject.file("../app/assets/fonts"))
        }
        variant.sources.res?.addGeneratedSourceDirectory(task, FaceResources::out)
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
    exclude("**/DiabloAssistModule.kt")
}

dependencies {
    compileOnly(libs.onnx)
    implementation(libs.mlkit.speech)
    implementation(libs.androidx.core.ktx)
    implementation(libs.kotlinx.coroutines.android)
    api(project(":wire"))
    testImplementation(libs.junit)
    testImplementation(libs.json)
}
