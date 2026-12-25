package com.jarwis.omega

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val executor = Executors.newSingleThreadExecutor()
    private lateinit var urlInput: EditText
    private lateinit var statusText: TextView
    private lateinit var webView: WebView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestJarwisPermissions()
        setContentView(buildLayout())
        configureWebView()
        val savedUrl = prefs().getString(KEY_PC_URL, DEFAULT_PC_URL) ?: DEFAULT_PC_URL
        urlInput.setText(savedUrl)
        loadMobileCompanion(savedUrl)
    }

    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
            return
        }
        super.onBackPressed()
    }

    override fun onDestroy() {
        try {
            executor.shutdownNow()
        } catch (_: Exception) {
        }
        super.onDestroy()
    }

    private fun buildLayout(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.rgb(2, 6, 23))
            layoutParams = LinearLayout.LayoutParams(-1, -1)
        }

        val header = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(10), dp(12), dp(8))
            background = panelBg()
        }
        val title = TextView(this).apply {
            text = "JARWIS OMEGA"
            setTextColor(Color.rgb(34, 211, 238))
            textSize = 18f
            typeface = Typeface.DEFAULT_BOLD
            letterSpacing = 0.08f
        }
        val subtitle = TextView(this).apply {
            text = "Mobil çekirdek · PC eşleşme köprüsü"
            setTextColor(Color.rgb(148, 163, 184))
            textSize = 11f
        }
        header.addView(title)
        header.addView(subtitle)

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(8), 0, 0)
        }
        urlInput = EditText(this).apply {
            setSingleLine(true)
            setTextColor(Color.WHITE)
            setHintTextColor(Color.rgb(100, 116, 139))
            hint = "http://PC-IP:8888"
            textSize = 13f
            setPadding(dp(10), 0, dp(10), 0)
            background = inputBg()
            layoutParams = LinearLayout.LayoutParams(0, dp(42), 1f)
        }
        val connect = actionButton("Bağlan") {
            val url = normalizeBaseUrl(urlInput.text?.toString().orEmpty())
            prefs().edit().putString(KEY_PC_URL, url).apply()
            loadMobileCompanion(url)
        }
        row.addView(urlInput)
        row.addView(connect)
        header.addView(row)

        val actions = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, dp(8), 0, 0)
        }
        actions.addView(actionButton("Sağlık") { checkHealth() })
        actions.addView(actionButton("Yenile") { webView.reload() })
        actions.addView(actionButton("İzinler") { requestJarwisPermissions() })
        header.addView(actions)

        statusText = TextView(this).apply {
            text = "Hazırlanıyor..."
            setTextColor(Color.rgb(148, 163, 184))
            textSize = 11f
            setPadding(0, dp(8), 0, 0)
        }
        header.addView(statusText)

        webView = WebView(this).apply {
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            setBackgroundColor(Color.rgb(2, 6, 23))
        }
        root.addView(header)
        root.addView(webView)
        return root
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        webView.webChromeClient = WebChromeClient()
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = false
            override fun onPageFinished(view: WebView, url: String) {
                statusText.text = "Bağlı: $url"
            }
        }
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            cacheMode = WebSettings.LOAD_DEFAULT
            mediaPlaybackRequiresUserGesture = false
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        }
        webView.addJavascriptInterface(JarwisAndroidBridge(), "JarwisAndroid")
    }

    private fun loadMobileCompanion(rawBase: String) {
        val base = normalizeBaseUrl(rawBase)
        val target = "$base/mobile"
        statusText.text = if (isNetworkReady()) "Açılıyor: $target" else "Ağ bağlantısı bekleniyor..."
        webView.loadUrl(target)
    }

    private fun checkHealth() {
        val base = normalizeBaseUrl(urlInput.text?.toString().orEmpty())
        statusText.text = "PC çekirdeği kontrol ediliyor..."
        executor.execute {
            val result = runCatching {
                val conn = URL("$base/api/health").openConnection() as HttpURLConnection
                conn.connectTimeout = 2500
                conn.readTimeout = 2500
                conn.requestMethod = "GET"
                conn.responseCode
            }.getOrDefault(-1)
            runOnUiThread {
                statusText.text = if (result == 200) "PC çekirdeği hazır." else "PC çekirdeğine ulaşılamadı. HTTP: $result"
            }
        }
    }

    private fun requestJarwisPermissions() {
        if (Build.VERSION.SDK_INT < 23) return
        val requested = mutableListOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) requested.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = requested.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), 807)
    }

    private fun isNetworkReady(): Boolean {
        val cm = getSystemService(CONNECTIVITY_SERVICE) as ConnectivityManager
        val network = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun actionButton(label: String, action: () -> Unit): Button =
        Button(this).apply {
            text = label
            textSize = 12f
            setTextColor(Color.WHITE)
            background = buttonBg()
            setOnClickListener { action() }
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(42)).apply {
                leftMargin = dp(6)
            }
        }

    private fun inputBg(): GradientDrawable =
        GradientDrawable().apply {
            cornerRadius = dp(10).toFloat()
            setColor(Color.rgb(15, 23, 42))
            setStroke(dp(1), Color.rgb(14, 116, 144))
        }

    private fun buttonBg(): GradientDrawable =
        GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(Color.rgb(8, 145, 178), Color.rgb(124, 58, 237))).apply {
            cornerRadius = dp(10).toFloat()
        }

    private fun panelBg(): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.rgb(8, 13, 30))
            setStroke(dp(1), Color.rgb(14, 116, 144))
        }

    private fun normalizeBaseUrl(raw: String): String {
        val trimmed = raw.trim().ifBlank { DEFAULT_PC_URL }
        val withScheme = if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) trimmed else "http://$trimmed"
        return withScheme.trimEnd('/')
    }

    private fun prefs() = getSharedPreferences("jarwis_mobile", Context.MODE_PRIVATE)
    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    inner class JarwisAndroidBridge {
        @JavascriptInterface
        fun toast(message: String) {
            runOnUiThread { Toast.makeText(this@MainActivity, message, Toast.LENGTH_SHORT).show() }
        }

        @JavascriptInterface
        fun pcBaseUrl(): String = normalizeBaseUrl(urlInput.text?.toString().orEmpty())
    }

    companion object {
        private const val KEY_PC_URL = "pc_url"
        private const val DEFAULT_PC_URL = "http://127.0.0.1:8888"
    }
}

