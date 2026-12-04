package com.cbkii.ts18launcher;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.content.Context;

import org.junit.Test;
import org.junit.After;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

/** Automatic cold-start admission is re-checked when the helper is spawned, not only when set. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 29, manifest = Config.NONE, application = android.app.Application.class)
public class NavigationDispatchAdmissionTest {
    private NavigationRootHelper helper;
    @After public void releaseDirectAdmission() {
        // These tests call admission without run(), whose finally normally releases the claim.
        if (helper != null) helper.releaseAutomaticLaunchClaim();
    }

    @Test public void automaticIsDowngradedWhenHomeAdmissionNoLongerHolds() {
        Context context = RuntimeEnvironment.getApplication();
        helper = new NavigationRootHelper(context);
        boolean[] admitted = {true};
        helper.admission = ignored -> admitted[0];
        helper.setColdLaunchPolicy("automatic", android.os.SystemClock.elapsedRealtime() + 8000L);
        assertEquals("automatic", helper.dispatchColdPolicy());
        assertTrue(com.cbkii.ts18launcher.navigation.NavigationAutomaticAdmission.isActive());
        assertEquals("deny", helper.dispatchColdPolicy());
        // Complete the first dispatch before testing a new admission after consent changes.
        releaseDirectAdmission();
        // A call, lock or HOME change after the policy was set must stop the spawn.
        admitted[0] = false;
        assertEquals("deny", helper.dispatchColdPolicy());
        assertFalse(com.cbkii.ts18launcher.navigation.NavigationAutomaticAdmission.isActive());
    }

    @Test public void expiredAndMissingConsentCannotClaimAutomaticLaunch() {
        helper = new NavigationRootHelper(RuntimeEnvironment.getApplication());
        helper.admission = ignored -> true;
        helper.setColdLaunchPolicy("automatic", android.os.SystemClock.elapsedRealtime());
        assertEquals("deny", helper.dispatchColdPolicy());
        assertFalse(com.cbkii.ts18launcher.navigation.NavigationAutomaticAdmission.isActive());
        helper.setColdLaunchPolicy("automatic");
        assertEquals("deny", helper.dispatchColdPolicy());
        assertFalse(com.cbkii.ts18launcher.navigation.NavigationAutomaticAdmission.isActive());
    }

    @Test public void explicitAndDeniedPoliciesAreUnchangedAtDispatch() {
        NavigationRootHelper helper = new NavigationRootHelper(RuntimeEnvironment.getApplication());
        helper.admission = ignored -> false;
        helper.setColdLaunchPolicy("manual");
        assertEquals("manual", helper.dispatchColdPolicy());
        helper.setColdLaunchPolicy("deny");
        assertEquals("deny", helper.dispatchColdPolicy());
        helper.setColdLaunchPolicy("unexpected");
        assertEquals("deny", helper.dispatchColdPolicy());
    }
}
