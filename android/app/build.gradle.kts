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
    }
    buildFeatures { compose = true }
    buildTypes {
        release {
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
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.activity.compose)
    implementation(libs.lifecycle.runtime)
    implementation(libs.coroutines.android)
}
