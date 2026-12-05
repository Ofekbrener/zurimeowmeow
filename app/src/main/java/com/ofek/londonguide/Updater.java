package com.ofek.londonguide;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.widget.ProgressBar;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Checks the repo's latest GitHub release on launch. Each CI run publishes tag
 * build-N with LondonGuide.apk, where N is also the APK's versionCode. When N
 * is higher than the installed versionCode, the user is offered the update;
 * the APK is downloaded to the cache and handed to Android's installer.
 */
final class Updater {

    private static final String LATEST_RELEASE =
            "https://api.github.com/repos/Ofekbrener/zurimeowmeow/releases/latest";
    private static final String TAG_PREFIX = "build-";
    private static final String APK_NAME = "LondonGuide.apk";

    private final Activity activity;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());

    Updater(Activity activity) {
        this.activity = activity;
    }

    void checkInBackground() {
        executor.execute(() -> {
            try {
                JSONObject release = new JSONObject(readText(LATEST_RELEASE));
                String tag = release.optString("tag_name", "");
                if (!tag.startsWith(TAG_PREFIX)) return;
                int latest = Integer.parseInt(tag.substring(TAG_PREFIX.length()));
                if (latest <= BuildConfig.VERSION_CODE) return;
                String apkUrl = findApkUrl(release.optJSONArray("assets"));
                if (apkUrl == null) return;
                main.post(() -> offer(latest, apkUrl));
            } catch (Exception ignored) {
                // Offline or GitHub unavailable: try again next launch.
            }
        });
    }

    void shutdown() {
        executor.shutdownNow();
    }

    private static String findApkUrl(JSONArray assets) {
        if (assets == null) return null;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject a = assets.optJSONObject(i);
            if (a != null && APK_NAME.equals(a.optString("name"))) {
                return a.optString("browser_download_url", null);
            }
        }
        return null;
    }

    private void offer(int latest, String apkUrl) {
        if (activity.isFinishing()) return;
        new AlertDialog.Builder(activity)
                .setTitle(R.string.update_title)
                .setMessage(activity.getString(R.string.update_message, BuildConfig.VERSION_CODE, latest))
                .setPositiveButton(R.string.update_now, (d, w) -> download(apkUrl))
                .setNegativeButton(R.string.update_later, null)
                .show();
    }

    private void download(String apkUrl) {
        ProgressBar bar = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
        bar.setIndeterminate(true);
        int pad = (int) (24 * activity.getResources().getDisplayMetrics().density);
        bar.setPadding(pad, pad, pad, pad);
        AlertDialog progress = new AlertDialog.Builder(activity)
                .setTitle(R.string.update_downloading)
                .setView(bar)
                .setCancelable(false)
                .show();

        executor.execute(() -> {
            try {
                File dir = new File(activity.getCacheDir(), "updates");
                if (!dir.isDirectory() && !dir.mkdirs()) throw new IllegalStateException("no cache dir");
                File apk = new File(dir, APK_NAME);
                HttpURLConnection c = open(apkUrl);
                int total = c.getContentLength();
                try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(apk)) {
                    byte[] buf = new byte[64 * 1024];
                    long done = 0;
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        out.write(buf, 0, n);
                        done += n;
                        if (total > 0) {
                            int pct = (int) (done * 100 / total);
                            main.post(() -> { bar.setIndeterminate(false); bar.setProgress(pct); });
                        }
                    }
                } finally {
                    c.disconnect();
                }
                main.post(() -> { progress.dismiss(); install(apk); });
            } catch (Exception e) {
                main.post(() -> {
                    progress.dismiss();
                    Toast.makeText(activity, R.string.update_failed, Toast.LENGTH_LONG).show();
                });
            }
        });
    }

    private void install(File apk) {
        Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".updates", apk);
        Intent intent = new Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            // Android shows its own install screen. The first time it also asks
            // to allow installs from London Guide.
            activity.startActivity(intent);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(activity, R.string.update_failed, Toast.LENGTH_LONG).show();
        }
    }

    private static HttpURLConnection open(String url) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setInstanceFollowRedirects(true);
        c.setRequestProperty("User-Agent", "LondonGuide-Android");
        if (url.startsWith("https://api.github.com/")) {
            c.setRequestProperty("Accept", "application/vnd.github+json");
        }
        if (c.getResponseCode() / 100 != 2) {
            int code = c.getResponseCode();
            c.disconnect();
            throw new IllegalStateException("HTTP " + code);
        }
        return c;
    }

    private static String readText(String url) throws Exception {
        HttpURLConnection c = open(url);
        try (InputStream in = c.getInputStream()) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
            return out.toString("UTF-8");
        } finally {
            c.disconnect();
        }
    }
}
