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
        val sslPinPrimary = (System.getenv("TRADEFAIR_SSL_PIN_PRIMARY") ?: "sha256/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=").trim()
        buildConfigField("String", "SSL_CERT_PIN_PRIMARY", "\"$sslPinPrimary\"")
        val sslPinBackup = (System.getenv("TRADEFAIR_SSL_PIN_BACKUP") ?: "sha256/BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=").trim()
        buildConfigField("String", "SSL_CERT_PIN_BACKUP", "\"$sslPinBackup\"")
        val gcpProjectNumber = (System.getenv("GOOGLE_CLOUD_PROJECT_NUMBER") ?: "").trim().toLongOrNull() ?: 0L
        buildConfigField("long", "GOOGLE_CLOUD_PROJECT_NUMBER", "${gcpProjectNumber}L")
    }

    signingConfigs {
        named("debug") {
            storeFile = file("${rootDir}/debug.keystore")
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            signingConfig = signingConfigs.getByName("debug")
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
