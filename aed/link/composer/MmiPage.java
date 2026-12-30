// 在桌面进程内常驻的原厂 HMI，整页仅加载一次，固定本机来源，无脚本到原生的通用接口
package me.i95.mib3simulator.link;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Rect;
import android.net.Uri;
import android.util.Log;
import android.view.MotionEvent;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.ByteArrayInputStream;
import java.util.Collections;
import java.util.function.Consumer;

final class MmiPage extends WebView {
    private static final String TAG = "AED-MMI";
    static final int STATUS_BOTTOM = AsterixRegions.TOP;
    // 1540×800 画面中，原厂通知横幅两侧各留出 15px，底层仍能接收触摸
    static final Rect BANNER = new Rect(15, 106, 1525, 285);
    private static final Rect STATUS = new Rect(0, 40, 1540, STATUS_BOTTOM);
    private final Consumer<String> events;
    private boolean full;
    private boolean banner;

    MmiPage(Activity host, Consumer<String> events) {
        super(host);
        this.events = events;
        setBackgroundColor(Color.TRANSPARENT);
        WebSettings settings = getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        setWebViewClient(new LocalClient());
        setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage message) {
                String value = message.message();
                if (value.startsWith("AED:") && value.length() < 80) {
                    events.accept(value.substring(4));
                } else if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR) {
                    String source = message.sourceId();
                    String file = source == null ? null : Uri.parse(source).getLastPathSegment();
                    if (file == null || !file.matches("[a-zA-Z0-9._-]{1,90}\\.js")) file = "page";
                    String kind = value.replaceFirst("^Uncaught ", "").split(":", 2)[0];
                    if (!kind.matches("[a-zA-Z]{1,24}Error")) kind = "Error";
                    Log.e(TAG, kind + " at " + file + ":" + message.lineNumber());
                }
                return true;
            }
        });
    }

    void setExpanded(boolean expanded, boolean banner) {
        full = expanded;
        this.banner = banner;
        setClipBounds(full ? null : new Rect(0, STATUS.top, STATUS.right, banner ? BANNER.bottom : STATUS.bottom));
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        // 只在按下时判定归属，跨区拖动和多指操作由同一视图完成
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN && !full) {
            int x = (int) event.getX();
            int y = (int) event.getY();
            if (!STATUS.contains(x, y) && !(banner && BANNER.contains(x, y))) return false;
        }
        super.dispatchTouchEvent(event);
        return true;
    }

    private static boolean local(Uri uri) {
        return "https".equals(uri.getScheme()) && Routes.ASSETS.equals(uri.getEncodedAuthority());
    }

    private final class LocalClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (request.isForMainFrame()) return !Routes.RESIDENT.equals(uri.toString());
            return !local(uri) && !"about:blank".equals(uri.toString());
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (local(uri)) return LocalAssets.read(request);
            if ("data".equals(uri.getScheme()) || "about:blank".equals(uri.toString())) {
                return null;
            }
            return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden",
                    Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse result) {
            if (request.isForMainFrame()) {
                Log.e(TAG, "MMI asset error " + result.getStatusCode());
                events.accept("error");
            }
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) {
                Log.e(TAG, "MMI load error " + error.getErrorCode());
                events.accept("error");
            }
        }
    }
}
