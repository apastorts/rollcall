package au.thegoodson.rollcall;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import android.content.Intent;

import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.junit.Test;
import org.junit.runner.RunWith;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Opens the app on an Android phone (an emulator in GitHub Actions). */
@RunWith(AndroidJUnit4.class)
public class AppTest {
    private static ActivityScenario<MainActivity> open(boolean demo) {
        return ActivityScenario.launch(new Intent(ApplicationProvider.getApplicationContext(), MainActivity.class).putExtra("demo", demo));
    }

    private static String js(ActivityScenario<MainActivity> app, String code) throws InterruptedException {
        String[] result = {""};
        CountDownLatch done = new CountDownLatch(1);
        app.onActivity(a -> a.web.evaluateJavascript(code, value -> { result[0] = value; done.countDown(); }));
        done.await(10, TimeUnit.SECONDS);
        return result[0];
    }

    private static void waitFor(ActivityScenario<MainActivity> app, String condition) throws InterruptedException {
        for (int i = 0; i < 180; i++) {
            if ("true".equals(js(app, "(() => { try { return !!(" + condition + ") } catch (e) { return false } })()"))) return;
            Thread.sleep(500);
        }
        throw new AssertionError(condition + "\nThe page says: " + js(app, "document.body.innerText.slice(0, 1500)"));
    }

    @Test
    public void demoShowsEveryDevice() throws Exception {
        try (ActivityScenario<MainActivity> app = open(true)) {
            waitFor(app, "$('summary').textContent.startsWith('23 devices on your network')");
            assertEquals("the page fits the screen", "true", js(app, "document.documentElement.scrollWidth <= innerWidth"));
            js(app, "document.querySelector('.row button').click()");
            waitFor(app, "!$('detail').hidden");
            app.onActivity(a -> a.getOnBackPressedDispatcher().onBackPressed());
            waitFor(app, "$('detail').hidden");
        }
    }

    @Test
    public void realScanFindsThisPhoneAndTheRouter() throws Exception {
        try (ActivityScenario<MainActivity> app = open(false)) {
            waitFor(app, "!scanning && lastScan && devices.size > 0");
            assertEquals("true", js(app, "[...devices.values()].some((d) => d.is_self && d.type === 'phone')"));
            assertEquals("true", js(app, "[...devices.values()].some((d) => d.is_gateway && d.online)"));
            assertTrue(js(app, "document.body.innerText").contains("this phone"));
        }
    }
}
