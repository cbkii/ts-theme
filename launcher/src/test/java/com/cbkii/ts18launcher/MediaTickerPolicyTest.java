package com.cbkii.ts18launcher;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class MediaTickerPolicyTest {
    @Test public void appLabelIsNeverPromotedAsNowPlayingMetadata() {
        MediaTickerPolicy.Display display = MediaTickerPolicy.resolve(
                "NavRadio+", "2CA 1053 AM", "NavRadio+", MediaSelection.RADIO);
        assertEquals("2CA 1053 AM", display.primary);
        assertEquals("", display.secondary);
    }

    @Test public void realTrackAndArtistRemainTwoLevelMetadata() {
        MediaTickerPolicy.Display display = MediaTickerPolicy.resolve(
                "Cannonball", "The Breeders", "Auxio", MediaSelection.MUSIC);
        assertEquals("Cannonball", display.primary);
        assertEquals("The Breeders", display.secondary);
    }

    @Test public void pairedAuxioCanPlayATrackNamedMusic() {
        MediaTickerPolicy.Display song = MediaTickerPolicy.resolve(
                "Music", "Artist", "Auxio", MediaSelection.MUSIC, "com.tw.media", "", "uid-1");
        assertEquals("Music", song.primary);
        assertEquals("Artist", song.secondary);
        for (String unverified : new String[] {"", "queue:3"}) {
            assertEquals("Artist", MediaTickerPolicy.resolve(
                    "Music", "Artist", "Auxio", MediaSelection.MUSIC, "com.tw.media", "", unverified).primary);
        }
        assertEquals("Artist", MediaTickerPolicy.resolve(
                "Music", "Artist", "Other", MediaSelection.MUSIC, "com.example.other", "", "uid-1").primary);
        assertEquals("", MediaTickerPolicy.resolve(
                "Music", "Auxio", "Auxio", MediaSelection.MUSIC, "com.tw.media", "", "uid-1").primary);
    }

    @Test public void emptySnapshotStaysEmptyInsteadOfShowingAppName() {
        MediaTickerPolicy.Display display = MediaTickerPolicy.resolve(
                "", "", "Auxio", MediaSelection.MUSIC);
        assertEquals("", display.primary);
        assertEquals("", display.secondary);
    }

    @Test public void duplicateAppLabelSecondaryIsDropped() {
        MediaTickerPolicy.Display display = MediaTickerPolicy.resolve(
                "Cannonball", "Auxio", "Auxio", MediaSelection.MUSIC);
        assertEquals("Cannonball", display.primary);
        assertEquals("", display.secondary);
    }

    @Test public void duplicateAppLabelInBothFieldsBecomesBlank() {
        MediaTickerPolicy.Display radio = MediaTickerPolicy.resolve(
                "NavRadio+", "NavRadio+", "NavRadio+", MediaSelection.RADIO);
        assertEquals("", radio.primary);
        assertEquals("", radio.secondary);

        MediaTickerPolicy.Display music = MediaTickerPolicy.resolve(
                "Auxio", "Auxio", "Auxio", MediaSelection.MUSIC);
        assertEquals("", music.primary);
        assertEquals("", music.secondary);
    }
}
