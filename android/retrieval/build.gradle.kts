plugins {
    alias(libs.plugins.android.library)
}

android {
    namespace = "dev.cortex.retrieval"
    compileSdk {
        version = release(libs.versions.compileSdk.get().toInt()) {
            minorApiLevel = libs.versions.compileSdkMinor.get().toInt()
        }
    }
    defaultConfig {
        minSdk = libs.versions.minSdk.get().toInt()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += providers.gradleProperty("cortex.abis").get().split(",") }
    }
    // The golden tests run on the computer and on the phone, because their Unicode tables differ.
    sourceSets {
        for (name in listOf("test", "androidTest")) {
            getByName(name) {
                kotlin.directories.add("src/sharedTest/kotlin")
                resources.directories.add("../../fixtures/golden")
            }
        }
    }
    // Only affects the test APK, see llm-native.
    packaging {
        jniLibs {
            useLegacyPackaging = true
            excludes += "**/libggml-cpu-android_armv9*.so"
        }
    }
}

dependencies {
    testImplementation(libs.junit)
    testImplementation(libs.json) // On a phone, Android's own copy is used.
    androidTestImplementation(project(":llm-native"))
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
}
