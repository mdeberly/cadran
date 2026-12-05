// Cadran pour Wear OS au format Watch Face Format (WFF) :
// APK sans code, uniquement des ressources (res/raw/watchface.xml).
plugins {
    id("com.android.application")
}

android {
    namespace = "com.cadran.watchface"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.cadran.watchface"
        // Wear OS 4 (API 33) minimum : Galaxy Watch6 et plus récentes.
        minSdk = 33
        targetSdk = 34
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
            // R8 supprime la classe R inutilisée : l'APK ne contient alors aucun code (exigé par WFF).
            isMinifyEnabled = true
            isShrinkResources = false
            signingConfig = signingConfigs.getByName("sideload")
        }
        debug {
            signingConfig = signingConfigs.getByName("sideload")
        }
    }
}
