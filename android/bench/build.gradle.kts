// Runs the Phase 0 benchmark without a cable, for example on Firebase Test Lab.
// Never part of the app: this module only builds a separate test APK.
plugins {
    alias(libs.plugins.android.test)
}

android {
    namespace = "dev.cortex.bench"
    compileSdk {
        version = release(libs.versions.compileSdk.get().toInt()) {
            minorApiLevel = libs.versions.compileSdkMinor.get().toInt()
        }
    }
    defaultConfig {
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = 36
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    targetProjectPath = ":app"
    // The test runs in its own process, so it survives when Android kills the app for using too much memory.
    experimentalProperties["android.experimental.self-instrumenting"] = true
}

dependencies {
    implementation(libs.androidx.junit)
    implementation(libs.test.runner)
}
