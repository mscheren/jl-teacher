plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val repoRoot: File = rootDir.parentFile

// One version for both apps: [project] version in pyproject.toml, for example 1.2.3 -> version code 10203
val appVersion: String = Regex("""(?m)^version = "(\d+\.\d+\.\d+)"""")
    .find(repoRoot.resolve("pyproject.toml").readText())?.groupValues?.get(1)
    ?: error("No version found in pyproject.toml")
val appVersionCode: Int = appVersion.split(".").fold(0) { code, part -> code * 100 + part.toInt() }

// Signing data from ~/.gradle/gradle.properties, never from the repository (see README.md)
val keystore: String? = providers.gradleProperty("jlTeacherKeystore").orNull

android {
    namespace = "dev.jlteacher.app"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        applicationId = "dev.jlteacher.app"
        minSdk = 26
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersion
        // arm64-v8a: phones, x86_64: emulator
        ndk { abiFilters += providers.gradleProperty("abis").getOrElse("arm64-v8a,x86_64").split(",") }
    }

    signingConfigs {
        if (keystore != null) {
            create("release") {
                storeFile = file(keystore)
                storePassword = providers.gradleProperty("jlTeacherKeystorePassword").get()
                keyAlias = providers.gradleProperty("jlTeacherKeyAlias").get()
                keyPassword = storePassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("release")
        }
        debug { applicationIdSuffix = ".debug" }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin { jvmToolchain(17) }

chaquopy {
    defaultConfig {
        version = "3.12"
        buildPython(repoRoot.resolve(".venv/bin/python").path)
        pip {
            options("--find-links", rootDir.resolve("wheels/dist").path)
            install("-r", rootDir.resolve("requirements.txt").path)
        }
    }
    // Python sources: the shared package in src/
    sourceSets.getByName("main") { setSrcDirs(listOf(repoRoot.resolve("src").path)) }
}

dependencies {
    implementation("androidx.activity:activity-ktx:1.10.1")
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.work:work-runtime:2.12.0")
}
