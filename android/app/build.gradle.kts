plugins {
    id("com.android.application")
}

android {
    namespace = "io.github.paulmona.clackboard"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.paulmona.clackboard"
        minSdk = 23
        targetSdk = 35
        versionName = "0.4.2"
        // Derived so every release can install over the last one: 0.2.0 is 200, 1.4.12 is 10412.
        versionCode = versionName!!.split(".").map(String::toInt).let { (a, b, c) -> a * 10000 + b * 100 + c }
    }

    // Release builds from the release workflow are signed with a fixed key from repository secrets, so a
    // new APK installs over the old one. Local builds fall back to the debug key.
    val keystore = System.getenv("CLACKBOARD_KEYSTORE")
    signingConfigs {
        if (keystore != null) {
            create("release") {
                storeFile = file(keystore)
                storePassword = System.getenv("CLACKBOARD_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("CLACKBOARD_KEY_ALIAS")
                keyPassword = System.getenv("CLACKBOARD_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystore != null) "release" else "debug")
        }
    }

    sourceSets["main"].assets.srcDirs("../../dist")

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
