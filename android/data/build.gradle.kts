plugins {
    alias(libs.plugins.android.library)
}

android {
    namespace = "dev.cortex.data"
    compileSdk {
        version = release(libs.versions.compileSdk.get().toInt()) {
            minorApiLevel = libs.versions.compileSdkMinor.get().toInt()
        }
    }
    ndkVersion = libs.versions.ndk.get()

    defaultConfig {
        minSdk = libs.versions.minSdk.get().toInt()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += providers.gradleProperty("cortex.abis").get().split(",") }
        externalNativeBuild { cmake { arguments += "-DCMAKE_BUILD_TYPE=Release" } }
    }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = libs.versions.cmake.get()
        }
    }
}

// The keyword queries are checked on the computer and on the phone, because their Unicode tables differ.
for (name in listOf("test", "androidTest")) {
    android.sourceSets.getByName(name) {
        kotlin.directories.add("src/sharedTest/kotlin")
        resources.directories.add("../../fixtures/golden")
    }
}

dependencies {
    api(project(":retrieval"))
    implementation(libs.sqlite.bundled)
    api(libs.coroutines.android)
    testImplementation(libs.junit)
    testImplementation(libs.json)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
}
