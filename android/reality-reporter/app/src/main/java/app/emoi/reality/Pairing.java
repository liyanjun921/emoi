package app.emoi.reality;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;

final class Pairing {
    private final URI endpoint;
    private final String token;

    Pairing(String endpoint, String token) {
        this.endpoint = URI.create(endpoint);
        this.token = token;
        if (!"https".equalsIgnoreCase(this.endpoint.getScheme()) || this.endpoint.getHost() == null
                || this.endpoint.getUserInfo() != null || this.endpoint.getQuery() != null
                || this.endpoint.getFragment() != null || this.endpoint.getRawPath() == null
                || !this.endpoint.getRawPath().matches(".*/emoi/reality/report/[0-9a-fA-F-]{36}")
                || !token.matches("[A-Za-z0-9_-]{43}")) {
            throw new IllegalArgumentException("Invalid pairing");
        }
    }

    int report(String json) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) endpoint.toURL().openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(8000);
            connection.setReadTimeout(8000);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Authorization", "Bearer " + token);
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            connection.setDoOutput(true);
            byte[] data = json.getBytes(StandardCharsets.UTF_8);
            connection.setFixedLengthStreamingMode(data.length);
            try (var body = connection.getOutputStream()) {
                body.write(data);
            }
            return connection.getResponseCode();
        } finally {
            connection.disconnect();
        }
    }
}
