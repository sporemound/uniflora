package garden.uniflora.splash;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class SplashActivity extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net/";
    private static final int OPEN_PATCH = 11;
    private static final int SAVE_FILE = 12;
    private static final int MAX_WAV_BYTES = 44 + 60 * 44100 * 2 * 2;
    private static final int MAX_PATCH = 500000;
    private static final String CSP = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline' blob:; worker-src blob:; child-src blob:; style-src 'unsafe-inline'; media-src blob: data:; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; base-uri 'none'\">";

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private File pendingExport;
    private boolean exporting;
    private boolean pageReady;
    private String restoredPatch;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (state != null) {
            String name = state.getString("pendingExport");
            if (name != null && name.matches("splash-[0-9]+\\.part")) {
                File file = new File(getCacheDir(), name);
                if (file.isFile()) { pendingExport = file; exporting = true; }
            }
            restoredPatch = state.getString("restoredPatch");
        }

        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(230, 233, 221));
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        frame.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override public WindowInsets onApplyWindowInsets(View view, WindowInsets insets) {
                if (Build.VERSION.SDK_INT >= 30) {
                    android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars()
                            | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                    view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                } else {
                    view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                            insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
                }
                return insets;
            }
        });

        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(241, 241, 230));
        frame.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(frame);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setBlockNetworkLoads(true);
        web.addJavascriptInterface(new FileBridge(), "UnifloraAndroid");

        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return true;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (ORIGIN.equals(uri.toString()) || "blob".equals(uri.getScheme()) || "data".equals(uri.getScheme())) return null;
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked", null,
                        new ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageFinished(WebView view, String url) {
                pageReady = true;
                restoreImportIfReady();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                       FileChooserParams ignored) {
                if (fileCallback != null) { callback.onReceiveValue(null); return true; }
                fileCallback = callback;
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/json", "text/plain",
                        "application/octet-stream"});
                try { startActivityForResult(intent, OPEN_PATCH); }
                catch (ActivityNotFoundException e) {
                    fileCallback.onReceiveValue(null);
                    fileCallback = null;
                    notifyUser("A document picker is unavailable.");
                }
                return true;
            }
        });
        try (InputStream asset = getAssets().open("Splash-Composer.html")) {
            String app = new String(readLimited(asset, 8 * 1024 * 1024), StandardCharsets.UTF_8);
            int head = app.indexOf("<head>");
            if (head < 0) throw new IOException("Missing application document");
            app = app.substring(0, head + 6) + CSP + app.substring(head + 6);
            web.loadDataWithBaseURL(ORIGIN, app, "text/html", "UTF-8", ORIGIN);
        } catch (IOException e) {
            notifyUser("Could not open the packaged composer.");
            finish();
        }
    }

    private void notifyUser(String message) {
        if (!isDestroyed()) Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    private void reportSave(String status) {
        if (isDestroyed()) return;
        web.evaluateJavascript("window.dispatchEvent(new CustomEvent('uniflora-native-save',{detail:{status:"
                + JSONObject.quote(status) + "}}))", null);
        if ("saved".equals(status)) notifyUser("Saved to the selected document.");
        if ("error".equals(status)) notifyUser("The file could not be saved.");
    }

    public final class FileBridge {
        @JavascriptInterface public void saveFile(String name, String mime, String base64) {
            int limit = "audio/wav".equals(mime) ? MAX_WAV_BYTES : MAX_PATCH;
            if (base64 == null || base64.isEmpty() || base64.length() > ((limit + 2) / 3) * 4
                    || !("audio/wav".equals(mime) || "application/json".equals(mime))) {
                runOnUiThread(new Runnable() { @Override public void run() { reportSave("error"); } });
                return;
            }
            runOnUiThread(new Runnable() { @Override public void run() {
                if (isDestroyed() || isFinishing()) return;
                if (exporting) { notifyUser("Finish the current save first."); return; }
                exporting = true;
                io.execute(new Runnable() { @Override public void run() { prepareExport(name, mime, base64); } });
            } });
        }
    }

    private void prepareExport(String name, String mime, String encoded) {
        File temporary = null;
        try {
            temporary = File.createTempFile("splash-", ".part", getCacheDir());
            try (OutputStream out = new FileOutputStream(temporary)) {
                // FileReader produces unwrapped Base64. Each slice ends on a quartet
                // boundary so long clips need only a small temporary decoding buffer.
                int limit = "audio/wav".equals(mime) ? MAX_WAV_BYTES : MAX_PATCH;
                int decodedSize = 0;
                for (int offset = 0; offset < encoded.length(); offset += 32768) {
                    int end = Math.min(offset + 32768, encoded.length());
                    byte[] bytes = Base64.decode(encoded.substring(offset, end), Base64.NO_WRAP);
                    decodedSize += bytes.length;
                    if (decodedSize > limit) throw new IOException("Unsupported size");
                    out.write(bytes);
                }
                if (decodedSize == 0) throw new IOException("Empty file");
            }
            final File ready = temporary;
            runOnUiThread(new Runnable() { @Override public void run() {
                if (isFinishing() || isDestroyed()) { ready.delete(); return; }
                pendingExport = ready;
                String extension = "audio/wav".equals(mime) ? ".wav" : ".json";
                String safe = name == null ? "uniflora-splash" : name.replaceAll("[^A-Za-z0-9_. -]", "-");
                if (safe.length() > 110) safe = safe.substring(0, 110);
                if (safe.isEmpty()) safe = "uniflora-splash";
                if (!safe.endsWith(extension)) safe += extension;
                Intent picker = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE, safe);
                try { startActivityForResult(picker, SAVE_FILE); }
                catch (ActivityNotFoundException e) { discardExport(); reportSave("error"); }
            } });
        } catch (IOException | IllegalArgumentException e) {
            if (temporary != null) temporary.delete();
            runOnUiThread(new Runnable() { @Override public void run() { exporting = false; reportSave("error"); } });
        }
    }

    private void discardExport() {
        if (pendingExport != null) pendingExport.delete();
        pendingExport = null;
        exporting = false;
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (uri != null && !"content".equals(uri.getScheme())) uri = null;
        final Uri chosen = uri;
        if (request == OPEN_PATCH) {
            if (fileCallback != null) {
                ValueCallback<Uri[]> callback = fileCallback;
                fileCallback = null;
                callback.onReceiveValue(chosen == null ? null : new Uri[]{chosen});
            } else if (chosen != null) {
                // The OS recreated the activity while the external picker was open.
                io.execute(new Runnable() { @Override public void run() { recoverImport(chosen); } });
            }
        } else if (request == SAVE_FILE) {
            if (chosen == null) { discardExport(); reportSave("cancelled"); return; }
            final File source = pendingExport;
            if (source == null || !source.isFile()) { discardExport(); reportSave("error"); return; }
            io.execute(new Runnable() { @Override public void run() {
                boolean success = false;
                try (InputStream in = new FileInputStream(source);
                     OutputStream out = getContentResolver().openOutputStream(chosen, "wt")) {
                    if (out == null) throw new IOException("No output stream");
                    byte[] buffer = new byte[32768];
                    int count;
                    while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
                    out.flush();
                    success = true;
                } catch (IOException | SecurityException e) { success = false; }
                final boolean saved = success;
                source.delete();
                runOnUiThread(new Runnable() { @Override public void run() {
                    pendingExport = null;
                    exporting = false;
                    reportSave(saved ? "saved" : "error");
                } });
            } });
        }
    }

    private void recoverImport(Uri uri) {
        try (InputStream in = getContentResolver().openInputStream(uri)) {
            if (in == null) throw new IOException("No input stream");
            String encoded = Base64.encodeToString(readLimited(in, MAX_PATCH), Base64.NO_WRAP);
            runOnUiThread(new Runnable() { @Override public void run() { restoredPatch = encoded; restoreImportIfReady(); } });
        } catch (IOException | SecurityException e) {
            runOnUiThread(new Runnable() { @Override public void run() { notifyUser("Could not open this patch. Choose it again in the composer."); } });
        }
    }

    private void restoreImportIfReady() {
        if (!pageReady || restoredPatch == null || isDestroyed()) return;
        String encoded = restoredPatch;
        restoredPatch = null;
        web.evaluateJavascript("(()=>{const input=document.getElementById('patch-file');if(!input)return;"
                + "const data=Uint8Array.from(atob(" + JSONObject.quote(encoded) + "),c=>c.charCodeAt(0));"
                + "const dt=new DataTransfer();dt.items.add(new File([data],'restored.splash.json',{type:'application/json'}));"
                + "input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));})()", null);
    }

    private static byte[] readLimited(InputStream source, int limit) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[16384];
        int count;
        while ((count = source.read(buffer)) != -1) {
            if (count > limit - output.size()) throw new IOException("File exceeds supported size");
            output.write(buffer, 0, count);
        }
        return output.toByteArray();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (pendingExport != null) state.putString("pendingExport", pendingExport.getName());

    }

    @Override protected void onDestroy() {
        if (fileCallback != null) { fileCallback.onReceiveValue(null); fileCallback = null; }
        if (isFinishing() && pendingExport != null) discardExport();
        io.shutdown();
        if (web != null) { web.removeJavascriptInterface("UnifloraAndroid"); web.destroy(); }
        super.onDestroy();
    }
}
