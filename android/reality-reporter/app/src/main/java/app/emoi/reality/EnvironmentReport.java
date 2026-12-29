package app.emoi.reality;

import org.json.JSONException;
import org.json.JSONObject;

/** Only send recent coarse environment labels. Screen and app sharing have a separate grant. */
final class EnvironmentReport {
    private EnvironmentReport() {}

    static void append(JSONObject report, JSONObject snapshot, long now) throws JSONException {
        if (snapshot == null) return;
        for (String key : new String[]{"posture", "motion", "light"}) {
            JSONObject slot = snapshot.optJSONObject(key);
            if (slot == null || slot.optBoolean("occluded")) continue;
            double age = now - slot.optDouble("observed_at", Double.NaN) * 1000;
            if (!Double.isFinite(age) || age < 0 || age >= 90_000) continue;
            String label = slot.optString("value", "");
            if (!label.isEmpty() && !"unknown".equals(label)) report.put(key, label);
        }
    }
}
