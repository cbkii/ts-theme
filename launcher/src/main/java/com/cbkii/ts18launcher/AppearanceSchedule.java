package com.cbkii.ts18launcher;

import java.time.ZonedDateTime;
import java.time.zone.ZoneOffsetTransition;

/** Binary wall-clock schedule: inclusive dawn, exclusive dusk, including overnight windows. */
final class AppearanceSchedule {
    private AppearanceSchedule() {}

    static boolean valid(int day, int night) {
        return anchor(day, LauncherPrefs.DEFAULT_DAY_START_MINUTES)
                != anchor(night, LauncherPrefs.DEFAULT_NIGHT_START_MINUTES);
    }

    static int effectiveDayStart(int day, int night) {
        return valid(day, night) ? anchor(day, LauncherPrefs.DEFAULT_DAY_START_MINUTES)
                : LauncherPrefs.DEFAULT_DAY_START_MINUTES;
    }

    static int effectiveNightStart(int day, int night) {
        return valid(day, night) ? anchor(night, LauncherPrefs.DEFAULT_NIGHT_START_MINUTES)
                : LauncherPrefs.DEFAULT_NIGHT_START_MINUTES;
    }

    static String resolve(int minuteOfDay, int dayStart, int nightStart) {
        int day = effectiveDayStart(dayStart, nightStart);
        int night = effectiveNightStart(dayStart, nightStart);
        return normalize(minuteOfDay - day) < normalize(night - day)
                ? LauncherPrefs.APPEARANCE_DAY : LauncherPrefs.APPEARANCE_NIGHT;
    }

    static long nextChangeMillis(ZonedDateTime now, int dayStart, int nightStart) {
        int minute = now.getHour() * 60 + now.getMinute();
        int day = effectiveDayStart(dayStart, nightStart);
        int night = effectiveNightStart(dayStart, nightStart);
        int untilDay = normalize(day - minute);
        int untilNight = normalize(night - minute);
        int minutes = Math.min(untilDay == 0 ? 1440 : untilDay, untilNight == 0 ? 1440 : untilNight);
        long delay = minutes * 60_000L - now.getSecond() * 1000L - now.getNano() / 1_000_000;
        // Re-evaluate at a skipped or repeated hour before using the new local clock.
        ZoneOffsetTransition change = now.getZone().getRules().nextTransition(now.toInstant());
        if (change != null)
            delay = Math.min(delay, change.getInstant().toEpochMilli() - now.toInstant().toEpochMilli());
        return Math.max(1L, delay);
    }

    private static int anchor(int value, int fallback) { return value < 0 ? fallback : normalize(value); }
    private static int normalize(int value) { return ((value % 1440) + 1440) % 1440; }
}
