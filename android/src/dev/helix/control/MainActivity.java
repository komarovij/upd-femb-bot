package dev.helix.control;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.KeyEvent;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {

    private static final String START_URL =
            "https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/control";

    private static final String OFFLINE_PAGE =
            "<!doctype html><meta name='viewport' content='width=device-width,initial-scale=1'>"
            + "<body style=\"margin:0;height:100vh;display:flex;flex-direction:column;"
            + "align-items:center;justify-content:center;gap:16px;background:#0b0d12;"
            + "color:#e8ecf4;font:16px/1.5 sans-serif;text-align:center;padding:24px\">"
            + "<div style='font-size:22px;letter-spacing:.16em;font-weight:800'>HELIX</div>"
            + "<div style='color:#8b95ab'>хост не отвечает</div>"
            + "<a href='retry' style='display:inline-block;padding:14px 28px;border-radius:14px;"
            + "background:#4cc2ff;color:#0b0d12;font-weight:700;text-decoration:none'>Повторить</a>"
            + "</body>";

    private WebView web;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b0d12"));
        web.setFitsSystemWindows(true);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setSupportZoom(false);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(settings.getUserAgentString() + " HelixApp/1.0");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    view.loadDataWithBaseURL(null, OFFLINE_PAGE, "text/html", "utf-8", null);
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if ("retry".equals(request.getUrl().toString())) {
                    view.loadUrl(START_URL);
                    return true;
                }
                return false;
            }
        });
        web.setWebChromeClient(new WebChromeClient());

        setContentView(web);
        if (state != null) {
            web.restoreState(state);
        } else {
            web.loadUrl(START_URL);
        }
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && web != null && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }
}
