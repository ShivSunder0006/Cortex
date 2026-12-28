plugins {
    alias(libs.plugins.android.library)
}

android {
    namespace = "dev.cortex.parser"
    compileSdk {
        version = release(libs.versions.compileSdk.get().toInt()) {
            minorApiLevel = libs.versions.compileSdkMinor.get().toInt()
        }
    }
    defaultConfig {
        minSdk = libs.versions.minSdk.get().toInt()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        consumerProguardFiles("consumer-rules.pro")
    }
    buildFeatures { aidl = true }
}

dependencies {
    implementation(project(":retrieval"))
    implementation(libs.coroutines.android)
    // Bouncy Castle is only needed for PDFs that are locked with a certificate. Those are refused.
    implementation(libs.pdfbox) { exclude(group = "org.bouncycastle") }
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
}
