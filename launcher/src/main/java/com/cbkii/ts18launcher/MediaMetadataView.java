package com.cbkii.ts18launcher;

import android.content.Context;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Two-level glanceable now-playing metadata.
 *
 * One submission carries the reconciled source and either the item or the
 * reason the source cannot play. Visibility and offline radio updates may
 * refresh the row independently of transport callbacks.
 */
final class MediaMetadataView extends LinearLayout {
    private final SlowMarqueeTextView primary;
    private final TextView secondary;
    private final MetadataFadeRow primaryRow;
    private final MetadataFadeRow secondaryRow;
    private final RadioMetadataResolver radioResolver;
    private MediaListenerService.Snapshot currentSnapshot;
    private String statusPrimary;
    private String statusSecondary = "";
    private String lastPrimary;
    private String lastSecondary;
    private String lastSourceIdentity;
    private boolean primaryCentered;
    private String selectedSource = MediaSelection.MUSIC;

    MediaMetadataView(Context context) {
        super(context);
        setOrientation(VERTICAL);
        setGravity(Gravity.CENTER_VERTICAL);
        int gap = AutomotiveUi.dimen(context, R.dimen.ui_metadata_padding_horizontal);
        setPadding(gap, 0, gap, 0);

        primary = new SlowMarqueeTextView(context);
        primary.setTextColor(AutomotiveUi.color(context, R.color.ui_text));
        primary.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,
                context.getResources().getDimension(R.dimen.ui_metadata_text));
        primary.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        primary.setGravity(Gravity.BOTTOM);
        primaryRow = new MetadataFadeRow(context, primary);
        addView(primaryRow, new LayoutParams(LayoutParams.MATCH_PARENT, 0, 1.15f));

        secondary = new TextView(context);
        secondary.setTextColor(AutomotiveUi.color(context, R.color.ui_text_secondary));
        secondary.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,
                context.getResources().getDimension(R.dimen.ui_metadata_secondary_text));
        secondary.setTypeface(Typeface.create("sans-serif", Typeface.NORMAL));
        secondary.setSingleLine(true);
        secondary.setHorizontallyScrolling(true);
        secondary.setGravity(Gravity.TOP);
        secondaryRow = new MetadataFadeRow(context, secondary);
        addView(secondaryRow, new LayoutParams(LayoutParams.MATCH_PARENT, 0, 0.85f));
        radioResolver = new RadioMetadataResolver(context, this::refreshVisibleMetadata);
    }

    void setSnapshot(MediaListenerService.Snapshot snapshot, String selected,
                     String primaryText, String secondaryText) {
        String nextPrimary = primaryText == null || primaryText.trim().isEmpty() ? null : primaryText.trim();
        String nextSecondary = nextPrimary == null || secondaryText == null ? "" : secondaryText.trim();
        boolean unchanged = selectedSource.equals(selected)
                && java.util.Objects.equals(nextPrimary, statusPrimary) && nextSecondary.equals(statusSecondary)
                && (nextPrimary != null || sameItem(currentSnapshot, snapshot));
        currentSnapshot = snapshot;
        selectedSource = selected;
        statusPrimary = nextPrimary;
        statusSecondary = nextSecondary;
        if (!unchanged) refreshVisibleMetadata();
    }

    // Playback, actions and observation time do not affect the row. A new
    // queue item with the same text must still restart the marquee hold.
    private static boolean sameItem(MediaListenerService.Snapshot a, MediaListenerService.Snapshot b) {
        return a == b || a != null && b != null
                && a.observationGeneration == b.observationGeneration && a.queueItemId == b.queueItemId
                && a.itemVerified == b.itemVerified && a.packageName.equals(b.packageName)
                && a.mediaId.equals(b.mediaId) && java.util.Objects.equals(a.sessionIdentity, b.sessionIdentity)
                && a.title.equals(b.title) && a.artist.equals(b.artist);
    }

    void applyAppearance() {
        primary.setTextColor(AutomotiveUi.color(getContext(), R.color.ui_text));
        secondary.setTextColor(AutomotiveUi.color(getContext(), R.color.ui_text_secondary));
        primaryRow.invalidate();
        secondaryRow.invalidate();
    }

    private void renderSnapshot(MediaListenerService.Snapshot snapshot) {
        String selected = selectedSource;
        boolean radio = MediaSelection.RADIO.equals(selected);
        String sourceIdentity = statusPrimary == null ? sourceIdentity(snapshot) : selected + ":status:" + statusPrimary;
        String appLabel = statusPrimary != null || snapshot == null || snapshot.packageName.isEmpty()
                ? "" : AppResolver.labelFor(getContext(), snapshot.packageName, "");
        MediaTickerPolicy.Display display = statusPrimary != null
                ? new MediaTickerPolicy.Display(statusPrimary, statusSecondary)
                : MediaTickerPolicy.resolve(
                snapshot == null ? "" : snapshot.title,
                snapshot == null ? "" : snapshot.artist,
                appLabel,
                selected,
                snapshot == null ? "" : snapshot.packageName,
                radio ? radioResolver.frequency(snapshot) : "",
                snapshot != null && snapshot.itemVerified ? snapshot.mediaId : "");

        if (radio != primaryCentered) {
            primaryCentered = radio;
            primary.setGravity(radio ? Gravity.CENTER_VERTICAL : Gravity.BOTTOM);
        }
        MediaMetadataPolicy.Change change = MediaMetadataPolicy.update(
                lastPrimary, lastSecondary, lastSourceIdentity, sourceIdentity,
                display.primary, display.secondary);
        lastSourceIdentity = sourceIdentity;
        if (change.primaryChanged) {
            if (change.primary.equals(lastPrimary)) {
                // Same title on a different queue item. No text change to restart the hold.
                primary.restartForItem();
            } else {
                lastPrimary = change.primary;
                primary.setText(change.primary);
                // A new line can change the parent fade even at the same scroll offset.
                primaryRow.invalidate();
            }
        }
        if (change.secondaryChanged) {
            lastSecondary = change.secondary;
            secondary.setText(change.secondary);
            secondaryRow.invalidate();
            secondaryRow.setVisibility(change.secondary.isEmpty() ? View.GONE : View.VISIBLE);
        }
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        refreshVisibleMetadata();
    }

    @Override protected void onDetachedFromWindow() {
        radioResolver.stop();
        super.onDetachedFromWindow();
    }

    @Override protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        refreshVisibleMetadata();
    }

    @Override protected void onVisibilityChanged(View changedView, int visibility) {
        super.onVisibilityChanged(changedView, visibility);
        refreshVisibleMetadata();
    }

    private void refreshVisibleMetadata() {
        if (radioResolver == null) return; // View construction can dispatch visibility callbacks.
        if (!isAttachedToWindow() || !isShown() || getWindowVisibility() != View.VISIBLE) {
            radioResolver.stop();
            return;
        }
        if (statusPrimary == null && MediaSelection.RADIO.equals(selectedSource)
                && currentSnapshot != null && RadioFrequency.needsDirectory(currentSnapshot.packageName,
                        currentSnapshot.title, currentSnapshot.artist)) {
            radioResolver.start();
        } else radioResolver.stop();
        renderSnapshot(currentSnapshot);
    }

    private String sourceIdentity(MediaListenerService.Snapshot snapshot) {
        String selected = selectedSource;
        String packageName = snapshot == null ? "" : snapshot.packageName;
        if (packageName.isEmpty()) {
            if (MediaSelection.RADIO.equals(selected)) {
                packageName = RadioProvider.resolvePackage(getContext());
            } else {
                packageName = LauncherPrefs.lastMusicPackage(getContext());
                if (packageName.isEmpty()) {
                    packageName = LauncherPrefs.packageFor(getContext(), LauncherPrefs.KEY_MUSIC);
                }
            }
        }
        return selected + ":" + packageName + ":" + (snapshot == null ? "" : snapshot.trackIdentity());
    }
}
