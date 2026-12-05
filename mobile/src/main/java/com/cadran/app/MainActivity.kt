package com.cadran.app

import android.content.ActivityNotFoundException
import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import java.io.File

class MainActivity : AppCompatActivity() {

    private companion object {
        /** APK du cadran embarqué dans les assets (copié depuis le module :watchface). */
        const val WATCH_APK_ASSET = "cadran-watchface.apk"
        const val WATCH_APK_NAME = "cadran-montre.apk"
        const val APK_MIME = "application/vnd.android.package-archive"
        const val GALAXY_WEARABLE = "com.samsung.android.app.watchmanager"
    }

    /** Aperçus des thèmes de couleur proposés sur la montre. */
    private val themePreviews = listOf(
        R.drawable.preview_theme_orange,
        R.drawable.preview_theme_blue,
        R.drawable.preview_theme_green,
        R.drawable.preview_theme_red,
        R.drawable.preview_theme_purple,
        R.drawable.preview_theme_gold,
        R.drawable.preview_theme_white,
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val content = findViewById<View>(R.id.content)
        ViewCompat.setOnApplyWindowInsetsListener(content) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(v.paddingLeft, bars.top + 20.dp, v.paddingRight, bars.bottom + 20.dp)
            insets
        }

        setupThemes()

        // Un appui sur l'aperçu alterne entre chiffres arabes orientaux et occidentaux.
        var western = false
        findViewById<ImageView>(R.id.preview).setOnClickListener { v ->
            western = !western
            (v as ImageView).setImageResource(
                if (western) R.drawable.watchface_preview_western else R.drawable.watchface_preview
            )
        }

        findViewById<View>(R.id.btnStore).setOnClickListener { openStore() }
        findViewById<View>(R.id.btnSend).setOnClickListener { shareWatchFace() }
        findViewById<View>(R.id.btnSave).setOnClickListener { saveToDownloads() }
        findViewById<View>(R.id.btnWearable).setOnClickListener { openGalaxyWearable() }

        val versionName = packageManager.getPackageInfo(packageName, 0).versionName ?: "1.0"
        findViewById<TextView>(R.id.version).text = getString(R.string.version, versionName)
    }

    private fun setupThemes() {
        val container = findViewById<LinearLayout>(R.id.themes)
        val preview = findViewById<ImageView>(R.id.preview)
        themePreviews.forEach { res ->
            val thumb = ImageView(this).apply {
                setImageResource(res)
                layoutParams = LinearLayout.LayoutParams(72.dp, 72.dp).apply { marginEnd = 12.dp }
                contentDescription = getString(R.string.themes_title)
                setOnClickListener { preview.setImageResource(res) }
            }
            container.addView(thumb)
        }
    }

    /** Copie l'APK du cadran depuis les assets vers le cache, pour le partager. */
    private fun extractWatchApk(): File {
        val dir = File(cacheDir, "apk").apply { mkdirs() }
        val out = File(dir, WATCH_APK_NAME)
        assets.open(WATCH_APK_ASSET).use { input ->
            out.outputStream().use { input.copyTo(it) }
        }
        return out
    }

    /** Partage l'APK vers une app d'installation (Wear Installer 2, Bugjaeger…). */
    private fun shareWatchFace() {
        try {
            val file = extractWatchApk()
            val uri = FileProvider.getUriForFile(this, "$packageName.files", file)
            val send = Intent(Intent.ACTION_SEND).apply {
                type = APK_MIME
                putExtra(Intent.EXTRA_STREAM, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(send, getString(R.string.share_title)))
        } catch (e: Exception) {
            toast(getString(R.string.error_generic, e.message ?: e.javaClass.simpleName))
        }
    }

    /** Enregistre l'APK dans le dossier Téléchargements (pour une installation via ADB depuis un PC). */
    private fun saveToDownloads() {
        try {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, WATCH_APK_NAME)
                put(MediaStore.Downloads.MIME_TYPE, APK_MIME)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val resolver = contentResolver
            val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: error("MediaStore indisponible")
            resolver.openOutputStream(uri).use { out ->
                requireNotNull(out)
                assets.open(WATCH_APK_ASSET).use { it.copyTo(out) }
            }
            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            toast(getString(R.string.saved_ok, WATCH_APK_NAME))
        } catch (e: Exception) {
            toast(getString(R.string.error_generic, e.message ?: e.javaClass.simpleName))
        }
    }

    private fun openStore() {
        val query = Uri.encode("Wear Installer 2")
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("market://search?q=$query&c=apps")))
        } catch (e: ActivityNotFoundException) {
            startActivity(
                Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/search?q=$query&c=apps"))
            )
        }
    }

    private fun openGalaxyWearable() {
        val launch = packageManager.getLaunchIntentForPackage(GALAXY_WEARABLE)
        if (launch != null) startActivity(launch) else toast(getString(R.string.no_wearable))
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()

    private val Int.dp: Int get() = (this * resources.displayMetrics.density).toInt()
}
