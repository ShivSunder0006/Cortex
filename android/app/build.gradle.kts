import groovy.json.JsonSlurper

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "dev.cortex.app"
    compileSdk {
        version = release(libs.versions.compileSdk.get().toInt()) {
            minorApiLevel = libs.versions.compileSdkMinor.get().toInt()
        }
    }

    defaultConfig {
        applicationId = "dev.cortex.app"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    buildTypes {
        debug {
            // Test packs from this computer, see cortex_ml/packs/server.py. The private half of this key is only for tests.
            buildConfigField("String", "PACK_KEY", "\"MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEg9dBHgOItyUUCHS7wMk5CVHYsRmybMwUIAikHzZcT53Qo4g40xzCh6B/MApRqvwJzbpC8pu30q9xJS2PLnAjxA==\"")
            buildConfigField("String", "PACK_URL", "\"http://127.0.0.1:8000\"")
        }
        release {
            // Empty until packs are published. The app then says that there are none yet.
            buildConfigField("String", "PACK_KEY", "\"\"")
            buildConfigField("String", "PACK_URL", "\"\"")
            optimization { enable = true }
            ndk { abiFilters += "arm64-v8a" }
        }
    }
    packaging {
        // Compressed native libraries keep the download small. ggml also has to scan a real
        // folder to pick the right CPU library, which needs them extracted on install.
        jniLibs {
            useLegacyPackaging = true
            // ggml prefers these on newer chips, but they read prompts 2 to 6 times slower than the
            // armv8.6 library, which the same phones can use. Measured on a Galaxy S24 FE, see ADR 0007.
            excludes += "**/libggml-cpu-android_armv9*.so"
        }
        resources { excludes += "/META-INF/{AL2.0,LGPL2.1}" }
    }
}

dependencies {
    implementation(project(":llm-native"))
    implementation(project(":data"))
    implementation(project(":parser"))
    implementation(project(":indexing"))
    implementation(project(":packs"))
    implementation(project(":core"))
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.activity.compose)
    implementation(libs.lifecycle.runtime)
    implementation(libs.coroutines.android)
    testImplementation(libs.junit)
    debugImplementation(libs.compose.test.manifest)
    androidTestImplementation(platform(libs.compose.bom))
    androidTestImplementation(libs.compose.test)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
}

/** Everybody who gets the app must be able to read the licenses of the libraries in it. A new library needs an entry in the list. */
abstract class CheckLicenses : DefaultTask() {
    @get:Input
    abstract val libraries: SetProperty<String>

    @get:InputDirectory
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val folder: DirectoryProperty

    @TaskAction
    fun check() {
        val list = JsonSlurper().parse(folder.file("list.json").get().asFile) as List<*>
        val entries = list.map { it as Map<*, *> }
        val covered = entries.flatMap { it["groups"] as List<*> }.map { it.toString() }
        val missing = libraries.get().filter { library -> covered.none { library.startsWith(it) } }
        if (missing.isNotEmpty()) throw GradleException("No license in assets/licenses/list.json for: ${missing.sorted()}")
        val texts = entries.mapNotNull { it["text"]?.toString() }.toSet() + "list.json"
        val files = folder.get().asFile.list().orEmpty().toSet()
        if (texts != files) throw GradleException("Files and list do not match: ${(texts - files) + (files - texts)}")
    }
}

androidComponents.onVariants(androidComponents.selector().withBuildType("release")) { variant ->
    val check = tasks.register<CheckLicenses>("checkLicenses") {
        folder = layout.projectDirectory.dir("src/main/assets/licenses")
        libraries = variant.runtimeConfiguration.incoming.resolutionResult.rootComponent.map { root ->
            val seen = mutableSetOf(root)
            val open = ArrayDeque(seen)
            while (open.isNotEmpty()) {
                open.removeFirst().dependencies.filterIsInstance<ResolvedDependencyResult>().forEach { if (seen.add(it.selected)) open.add(it.selected) }
            }
            seen.mapNotNull { (it.id as? ModuleComponentIdentifier)?.let { id -> "${id.group}:${id.module}" } }.toSet()
        }
    }
    tasks.matching { it.name == "assembleRelease" }.configureEach { dependsOn(check) }
}
