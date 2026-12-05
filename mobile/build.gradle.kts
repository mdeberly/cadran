// Application compagnon pour le téléphone (Galaxy S23) :
// présente le cadran et permet d'envoyer l'APK du cadran vers la montre.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.cadran.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.cadran.app"
        minSdk = 29
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    signingConfigs {
        create("sideload") {
            storeFile = rootProject.file("keystore/cadran.jks")
            storePassword = "cadran-sideload"
            keyAlias = "cadran"
            keyPassword = "cadran-sideload"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("sideload")
        }
        debug {
            signingConfig = signingConfigs.getByName("sideload")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/watchApk"))
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

// L'APK du cadran (module :watchface) est embarqué dans les assets de l'app.
val copyWatchFaceApk by tasks.registering(Copy::class) {
    dependsOn(":watchface:assembleRelease")
    from(project(":watchface").layout.buildDirectory.file("outputs/apk/release/watchface-release.apk"))
    into(layout.buildDirectory.dir("generated/watchApk"))
    rename { "cadran-watchface.apk" }
}
tasks.named("preBuild") { dependsOn(copyWatchFaceApk) }

dependencies {
    implementation("androidx.appcompat:appcompat:1.7.1")
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("com.google.android.material:material:1.12.0")
}
