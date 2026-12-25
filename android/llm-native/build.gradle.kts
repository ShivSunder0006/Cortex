plugins {
    alias(libs.plugins.android.library)
}

android {
    namespace = "dev.cortex.llm"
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
        externalNativeBuild {
            cmake {
                arguments += listOf(
                    "-DANDROID_STL=c++_shared",
                    // Always optimised, also in debug builds. Unoptimised inference is unusably
                    // slow, and benchmarks run from the debug app.
                    "-DCMAKE_BUILD_TYPE=Release",
                    // Each compiler can need several hundred MB, so one per CPU thread is too many.
                    "-DCMAKE_JOB_POOLS=compile=${providers.gradleProperty("cortex.nativeJobs").get()}",
                    "-DCMAKE_JOB_POOL_COMPILE=compile",
                )
                // Do not name targets here. Gradle would then package only those and what they link to,
                // and leave out ggml's CPU libraries, which are loaded at runtime.
            }
        }
    }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = libs.versions.cmake.get()
        }
    }
    // Only affects the test APK. ggml looks for its CPU libraries in a real folder.
    packaging {
        jniLibs {
            useLegacyPackaging = true
            excludes += "**/libggml-cpu-android_armv9*.so" // Same choice as in the app, see ADR 0007.
        }
    }
}

dependencies {
    implementation(libs.coroutines.android)
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.test.runner)
    androidTestImplementation(libs.coroutines.test)
}
