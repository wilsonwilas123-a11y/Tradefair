// ---------------------------------------------------------------------------
// Release readiness. Nothing secret lives in this file. Values come from the
// environment. See docs/ANDROID_RELEASE.md for setup.
//
// Release tasks are checked before execution. If any required value is
// missing or invalid, the build stops with a list of every problem. There is
// no fallback to debug signing and no fallback to placeholder pins.
// Debug builds are not affected.
// ---------------------------------------------------------------------------
fun envValue(name: String): String = (System.getenv(name) ?: "").trim()

val releaseSigningEnv = listOf(
    "RELEASE_KEYSTORE_PATH",
    "RELEASE_KEYSTORE_PASSWORD",
    "RELEASE_KEY_ALIAS",
    "RELEASE_KEY_PASSWORD",
)

// A pin is "sha256/" + base64 of a 32-byte SHA-256 digest: 43 characters, then one "=".
val sslPinFormat = Regex("^sha256/[A-Za-z0-9+/]{43}=$")
// Placeholder check: the 43-character body is one repeated character (for example AAAA... or BBBB...).
val sslPinPlaceholder = Regex("^sha256/(.)\\1{42}=$")

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
}

android {
    namespace = "com.aistudio.tradefair"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.aistudio.tradefair.ngmxkp"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "3.0.0"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        val apiBaseUrl = (System.getenv("TRADEFAIR_API_BASE_URL") ?: "").trim()
        buildConfigField("String", "TRADEFAIR_API_BASE_URL", "\"$apiBaseUrl\"")
        val googleWebClientId = (System.getenv("GOOGLE_CLIENT_ID") ?: System.getenv("EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID") ?: "").trim()
        buildConfigField("String", "GOOGLE_WEB_CLIENT_ID", "\"$googleWebClientId\"")
        val appleClientId = (System.getenv("APPLE_CLIENT_ID") ?: "").trim()
        buildConfigField("String", "APPLE_CLIENT_ID", "\"$appleClientId\"")
        val sslPinPrimary = envValue("TRADEFAIR_SSL_PIN_PRIMARY")
        buildConfigField("String", "SSL_CERT_PIN_PRIMARY", "\"$sslPinPrimary\"")
        val sslPinBackup = envValue("TRADEFAIR_SSL_PIN_BACKUP")
        buildConfigField("String", "SSL_CERT_PIN_BACKUP", "\"$sslPinBackup\"")
        val gcpProjectNumber = (System.getenv("GOOGLE_CLOUD_PROJECT_NUMBER") ?: "").trim().toLongOrNull() ?: 0L
        buildConfigField("long", "GOOGLE_CLOUD_PROJECT_NUMBER", "${gcpProjectNumber}L")
    }

    signingConfigs {
        named("debug") {
            // Debug builds only (standard Android debug key, already tracked in the repo).
            // Release signing never uses this file; see the release block and docs/ANDROID_RELEASE.md.
            storeFile = file("${rootDir}/frontend/android/app/debug.keystore")
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
        // Release signing comes only from the environment (see docs/ANDROID_RELEASE.md).
        // Unset values are empty here. The taskGraph guard below stops the build before
        // any release task runs, so no unsigned or debug-signed release can be produced.
        create("release") {
            storeFile = envValue("RELEASE_KEYSTORE_PATH").takeIf { it.isNotEmpty() }?.let { file(it) }
            storePassword = envValue("RELEASE_KEYSTORE_PASSWORD")
            keyAlias = envValue("RELEASE_KEY_ALIAS")
            keyPassword = envValue("RELEASE_KEY_PASSWORD")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            signingConfig = signingConfigs.getByName("release")
        }
        debug {
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

ksp {
    arg("room.generateKotlin", "true")
}

// Fail loudly before any release task runs. Any release packaging task blocks the
// build until every required setting is present and valid.
gradle.taskGraph.whenReady {
    val releaseRequested = allTasks.any { task ->
        task.project == project &&
            listOf("assemble", "bundle", "package", "sign", "publish").any { task.name.startsWith(it) } &&
            task.name.contains("Release")
    }
    if (!releaseRequested) return@whenReady

    val problems = mutableListOf<String>()

    for (name in releaseSigningEnv) {
        if (envValue(name).isEmpty()) problems += "$name is not set"
    }
    val keystorePath = envValue("RELEASE_KEYSTORE_PATH")
    if (keystorePath.isNotEmpty() && !project.file(keystorePath).isFile) {
        problems += "RELEASE_KEYSTORE_PATH does not point to an existing file"
    }

    val primaryPin = envValue("TRADEFAIR_SSL_PIN_PRIMARY")
    val backupPin = envValue("TRADEFAIR_SSL_PIN_BACKUP")
    for ((label, pin) in listOf("TRADEFAIR_SSL_PIN_PRIMARY" to primaryPin, "TRADEFAIR_SSL_PIN_BACKUP" to backupPin)) {
        when {
            pin.isEmpty() -> problems += "$label is not set (both pins are required)"
            !sslPinFormat.matches(pin) -> problems += "$label is not in the form sha256/<44-character base64>"
            sslPinPlaceholder.matches(pin) -> problems += "$label is a placeholder value, not a real pin"
        }
    }
    if (primaryPin.isNotEmpty() && primaryPin == backupPin) {
        problems += "TRADEFAIR_SSL_PIN_BACKUP must differ from TRADEFAIR_SSL_PIN_PRIMARY"
    }

    if (problems.isNotEmpty()) {
        throw GradleException(
            "Release build blocked. Fix these settings (see docs/ANDROID_RELEASE.md):\n  - " +
                problems.joinToString("\n  - ")
        )
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)

    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material3.window.size)
    implementation(libs.androidx.material.icons.extended)
    implementation(libs.androidx.navigation.compose)

    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)

    implementation(libs.androidx.datastore.preferences)
    implementation(libs.androidx.credentials)
    implementation(libs.androidx.credentials.play.services.auth)
    implementation(libs.googleid)
    implementation(libs.coil.compose)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.okhttp)
    implementation(libs.play.integrity)
    implementation(libs.androidx.security.crypto)

    debugImplementation(libs.androidx.ui.tooling)
}
