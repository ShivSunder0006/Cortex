plugins {
    alias(libs.plugins.android.library)
}

android {
    namespace = "dev.cortex.packs"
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
    // Only affects the test APK, see llm-native.
    packaging {
        jniLibs {
            useLegacyPackaging = true
            excludes += "**/libggml-cpu-android_armv9*.so"
        }
    }
}

dependencies {
    api(project(":data"))
    implementation(project(":llm-native"))
    implementation(libs.coroutines.android)
    testImplementation(libs.junit)
    testImplementation(libs.json)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
}

// A list that was signed with openssl, to check that Android accepts it.
android.sourceSets.getByName("test") { resources.directories.add("../../fixtures/packs") }
