package app.emoi.reality;

import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class EnvironmentReportTest {
    @Test public void environmentDoesNotIncludeScreenAppOrRawSensorData() throws Exception {
        var c = new DeviceContextClassifier();
        c.updateScreen(true, 1000);
        c.updateForegroundApp("test.hidden", 1000);
        c.updateLight(65f, 1000);
        c.updateProximity(9f, 5f, 1000);
        for (long now : new long[]{1000, 3200}) {
            c.updateMotion(0.1f, now);
            c.updateGravity(0f, 9.8f, 0f, now);
        }
        var payload = new JSONObject();
        EnvironmentReport.append(payload, c.snapshot(3300), 3300);
        assertEquals("portrait", payload.getString("posture"));
        assertEquals("still", payload.getString("motion"));
        assertEquals("indoor_soft", payload.getString("light"));
        assertEquals(3, payload.length());
    }

    @Test public void disabledStaleFutureAndOccludedSamplesAreDropped() throws Exception {
        var c = new DeviceContextClassifier();
        c.updateLight(60f, 1000);
        var result = new JSONObject();
        EnvironmentReport.append(result, null, 1000);
        EnvironmentReport.append(result, c.snapshot(1000), 999);
        EnvironmentReport.append(result, c.snapshot(1000), 91000);
        c.updateProximity(0f, 5f, 1500);
        c.updateLight(0.5f, 2000);
        EnvironmentReport.append(result, c.snapshot(2100), 2100);
        assertEquals(0, result.length());
    }
}
