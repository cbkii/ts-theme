package com.cbkii.ts18launcher;

/** Framework-free cadence for CompactStartupClient's bounded Maps evidence reads. */
final class CompactStartupPollPolicy {
    private CompactStartupPollPolicy() {}

    /**
     * Next periodic evidence read, or -1 for none: 500 ms while a serving peer has no renderer
     * yet; without a provider, refresh cold consent halfway through its 8 s validity.
     * Explicit requests and authenticated peer changes still refresh immediately.
     */
    static long delayMs(boolean compatible, boolean consentOnly, boolean rendererReady, int failures) {
        if (compatible && !consentOnly) return rendererReady ? -1L : 500L;
        if (failures <= 0) return -1L;
        if (consentOnly) return 4000L;
        return Math.min(3000L, 500L * failures);
    }

}
