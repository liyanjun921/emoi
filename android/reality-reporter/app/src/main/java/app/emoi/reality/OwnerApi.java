package app.emoi.reality;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.regex.Pattern;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class OwnerApi {
    private static final String KEYSTORE = "AndroidKeyStore";
    private static final String KEY = "emoi-owner-login";
    private static final Pattern ID = Pattern.compile("[A-Za-z0-9_-]{1,80}");
    final String base;
    private final String token;

    OwnerApi(String base, String token) {
        URI address;
        try {
            address = URI.create(base.trim());
        } catch (IllegalArgumentException malformed) {
            throw new IllegalArgumentException("请填写 HTTPS 服务器地址。");
        }
        if (!"https".equalsIgnoreCase(address.getScheme()) || address.getHost() == null
                || address.getRawUserInfo() != null || address.getRawQuery() != null || address.getRawFragment() != null
                || address.getRawPath() == null || !address.getRawPath().matches("(/[A-Za-z0-9_-]+)*/?")) {
            throw new IllegalArgumentException("请填写 HTTPS 服务器地址。");
        }
        if (token.isEmpty() || token.length() > 1024 || token.chars().anyMatch(ch -> ch < 33 || ch > 126)) {
            throw new IllegalArgumentException("请输入 Émoi 网页使用的连接密钥。");
        }
        String path = address.getRawPath().replaceFirst("/$", "");
        this.base = "https://" + address.getRawAuthority() + (path.isEmpty() ? "/relay" : path);
        this.token = token;
    }

    static String id(String value) {
        if (!ID.matcher(value).matches()) throw new IllegalArgumentException("服务器返回了无效编号。");
        return value;
    }

    HttpURLConnection replyEvents(String room) throws IOException {
        var stream = (HttpURLConnection) URI.create(base + "/emoi/v2/conversations/" + id(room)
                + "/reply-events").toURL().openConnection();
        stream.setInstanceFollowRedirects(false);
        stream.setConnectTimeout(8000);
        stream.setReadTimeout(150000);
        stream.setUseCaches(false);
        stream.setRequestProperty("Authorization", "Bearer " + token);
        stream.setRequestProperty("Accept", "text/event-stream");
        stream.setRequestProperty("Accept-Encoding", "identity");
        return stream;
    }

    JSONObject request(String method, String path, JSONObject body) throws Exception {
        if (!path.startsWith("/") || path.startsWith("//")) throw new IllegalArgumentException("无效的服务器路径。");
        var connection = (HttpURLConnection) URI.create(base + path).toURL().openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(8_000);
            connection.setReadTimeout(12_000);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Authorization", "Bearer " + token);
            connection.setRequestProperty("Accept", "application/json");
            if (body != null) {
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(bytes.length);
                try (var output = connection.getOutputStream()) {
                    output.write(bytes);
                }
            }
            int status = connection.getResponseCode();
            if (status < 200 || status >= 300) throw new HttpError(status);
            try (var stream = connection.getInputStream(); var buffer = new ByteArrayOutputStream()) {
                byte[] chunk = new byte[8192];
                int length;
                while ((length = stream.read(chunk)) != -1) {
                    if (buffer.size() + length > 8_000_000) throw new IOException("返回内容过大");
                    buffer.write(chunk, 0, length);
                }
                return new JSONObject(new String(buffer.toByteArray(), StandardCharsets.UTF_8));
            }
        } finally {
            connection.disconnect();
        }
    }

    private static android.content.SharedPreferences prefs(Context context) {
        return context.getSharedPreferences("owner", Context.MODE_PRIVATE);
    }

    void save(Context context) throws Exception {
        var store = KeyStore.getInstance(KEYSTORE);
        store.load(null);
        if (!store.containsAlias(KEY)) {
            var generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE);
            generator.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        var cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, (SecretKey) store.getKey(KEY, null));
        cipher.updateAAD(base.getBytes(StandardCharsets.UTF_8));
        byte[] data = cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
        if (!prefs(context).edit().putString("base", base)
                .putString("token", Base64.encodeToString(data, Base64.NO_WRAP))
                .putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP)).commit()) {
            throw new IOException("无法保存登录信息");
        }
    }

    static OwnerApi restore(Context context) throws Exception {
        var values = prefs(context);
        if (!values.contains("token")) return null;
        String base = values.getString("base", "");
        var store = KeyStore.getInstance(KEYSTORE);
        store.load(null);
        var cipher = Cipher.getInstance("AES/GCM/NoPadding");
        byte[] iv = Base64.decode(values.getString("iv", ""), Base64.NO_WRAP);
        cipher.init(Cipher.DECRYPT_MODE, (SecretKey) store.getKey(KEY, null), new GCMParameterSpec(128, iv));
        cipher.updateAAD(base.getBytes(StandardCharsets.UTF_8));
        byte[] token = cipher.doFinal(Base64.decode(values.getString("token", ""), Base64.NO_WRAP));
        return new OwnerApi(base, new String(token, StandardCharsets.UTF_8));
    }

    static void forget(Context context) {
        prefs(context).edit().clear().apply();
    }

    static final class HttpError extends IOException {
        final int status;
        HttpError(int status) {
            super("服务器返回 HTTP " + status);
            this.status = status;
        }
    }
}
