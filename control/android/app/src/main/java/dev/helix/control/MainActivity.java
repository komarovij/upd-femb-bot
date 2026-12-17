package dev.helix.control;

import android.content.SharedPreferences;
import android.os.Bundle;
import android.text.InputType;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

/**
 * Оболочка вокруг веб-пульта: показывает /control с хоста бота.
 * Долгое нажатие на экран открывает смену адреса.
 */
public class MainActivity extends AppCompatActivity {

    private static final String PREFS = "helix";
    private static final String KEY_URL = "control_url";
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);

        web = new WebView(this);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        web.setWebViewClient(new WebViewClient());
        web.setBackgroundColor(0xFF0B0D12);
        setContentView(web);

        web.setOnLongClickListener(view -> {
            askUrl();
            return true;
        });

        String url = prefs().getString(KEY_URL, "");
        if (url == null || url.isEmpty()) {
            askUrl();
        } else {
            web.loadUrl(url);
        }
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, MODE_PRIVATE);
    }

    private void askUrl() {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        input.setHint("https://хост/control");
        String current = prefs().getString(KEY_URL, "");
        if (current != null && !current.isEmpty()) {
            input.setText(current);
        }

        new AlertDialog.Builder(this)
                .setTitle("Адрес пульта")
                .setView(input)
                .setCancelable(false)
                .setPositiveButton("Открыть", (dialog, which) -> {
                    String value = input.getText().toString().trim();
                    if (value.isEmpty()) {
                        return;
                    }
                    if (!value.startsWith("http")) {
                        value = "https://" + value;
                    }
                    prefs().edit().putString(KEY_URL, value).apply();
                    web.loadUrl(value);
                })
                .setNegativeButton("Отмена", null)
                .show();
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
