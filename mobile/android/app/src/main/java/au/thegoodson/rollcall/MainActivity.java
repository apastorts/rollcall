package au.thegoodson.rollcall;

import android.annotation.SuppressLint;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Starts the Python scanner inside the app and shows its page. */
public class MainActivity extends ComponentActivity {
    private static final int FIELD = Color.rgb(15, 59, 50);
    private static final ExecutorService worker = Executors.newSingleThreadExecutor(); // Python calls, one at a time
    private static boolean unpacked;

    WebView web;
    private FrameLayout root;
    private TextView message;
    private WifiManager.MulticastLock multicast;
    private boolean ready;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        root = new FrameLayout(this);
        root.setBackgroundColor(FIELD);
        message = new TextView(this);
        message.setText("Starting the scanner");
        message.setTextColor(Color.rgb(242, 250, 246));
        message.setTextSize(18);
        message.setGravity(Gravity.CENTER);
        message.setPadding(64, 64, 64, 64);
        root.addView(message, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        createWebView();
        setContentView(root);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        // Without this Android drops the replies in which devices say their name.
        multicast = ((WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE)).createMulticastLock("rollcall");
        multicast.setReferenceCounted(false);

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() { // closes the details first, then leaves
                web.evaluateJavascript("typeof picked !== 'undefined' && picked ? (close(), true) : false",
                        closed -> { if (!"true".equals(closed)) moveTaskToBack(true); });
            }
        });

        boolean demo = getIntent().getBooleanExtra("demo", false);
        worker.execute(() -> {
            try {
                String url = start(demo);
                runOnUiThread(() -> { ready = true; web.loadUrl(url); });
            } catch (Exception e) {
                runOnUiThread(() -> message.setText("Rollcall could not start its scanner.\n\n" + e.getMessage()));
            }
        });
    }

    private String start(boolean demo) throws IOException {
        Context app = getApplicationContext();
        if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
        PyObject mobile = Python.getInstance().getModule("mobile");
        if (!unpacked) {
            File zip = new File(app.getCacheDir(), "rollcall.zip");
            try (InputStream in = app.getAssets().open("rollcall.zip"); OutputStream out = Files.newOutputStream(zip.toPath())) {
                byte[] buffer = new byte[65536];
                for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            }
            mobile.callAttr("unpack", zip.getPath(), new File(app.getFilesDir(), "page").getPath());
            unpacked = true;
        }
        PyObject info = PyObject.fromJava(new PhoneNetwork(app)).get("info");
        return mobile.callAttr("start", new File(app.getFilesDir(), "devices").getPath(), info, demo, true).toString();
    }

    @SuppressLint("SetJavaScriptEnabled") // it only ever shows our own page
    private void createWebView() {
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (isOurs(request.getUrl())) return false;
                openOutside(request.getUrl());
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                message.setVisibility(android.view.View.GONE);
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                root.removeView(view);
                view.destroy();
                recreate();
                return true;
            }
        });
        web.setDownloadListener((url, agent, disposition, type, length) -> { if (isOurs(Uri.parse(url))) shareCsv(); });
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private static boolean isOurs(Uri uri) {
        return "127.0.0.1".equals(uri.getHost());
    }

    private void openOutside(Uri uri) {
        if (!"http".equals(uri.getScheme()) && !"https".equals(uri.getScheme())) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException ignored) { // no browser on this phone
        }
    }

    private void shareCsv() {
        worker.execute(() -> {
            String path = Python.getInstance().getModule("mobile").callAttr("save_csv", new File(getCacheDir(), "share").getPath()).toString();
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".share", new File(path));
            Intent send = new Intent(Intent.ACTION_SEND).setType("text/csv").putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            send.setClipData(android.content.ClipData.newRawUri("", uri));
            runOnUiThread(() -> startActivity(Intent.createChooser(send, "Save or send the list")));
        });
    }

    @Override
    protected void onStart() {
        super.onStart();
        multicast.acquire();
        if (ready) worker.execute(() -> {
            String url = Python.getInstance().getModule("mobile").callAttr("ensure").toString();
            if (!url.isEmpty()) runOnUiThread(() -> web.loadUrl(url));
        });
    }

    @Override
    protected void onStop() {
        multicast.release();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        root.removeView(web);
        web.destroy();
        super.onDestroy();
    }
}
