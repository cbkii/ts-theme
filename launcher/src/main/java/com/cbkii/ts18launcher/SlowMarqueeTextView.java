package com.cbkii.ts18launcher;

import android.animation.ValueAnimator;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.AttributeSet;
import android.view.View;
import android.widget.TextView;

/** Endless low-speed marquee with five-second readable holds at both ends. */
final class SlowMarqueeTextView extends TextView {
    static final long HOLD_MS = 5000L;
    private static final float SPEED_DP_PER_SECOND = 24f;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final SlowMarqueeSchedule schedule = new SlowMarqueeSchedule();
    private int scheduledToken;
    private final Runnable restart = () -> startMarquee(scheduledToken);

    SlowMarqueeTextView(Context context) { super(context); init(); }
    SlowMarqueeTextView(Context context, AttributeSet attrs) { super(context, attrs); init(); }

    private void init() {
        setSingleLine(true);
        setHorizontalFadingEdgeEnabled(true);
        setFadingEdgeLength(18);
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        scheduleFromStart();
    }

    @Override protected void onDetachedFromWindow() {
        cancelMarquee();
        super.onDetachedFromWindow();
    }

    @Override protected void onVisibilityChanged(View changedView, int visibility) {
        super.onVisibilityChanged(changedView, visibility);
        if (handler == null || !isAttachedToWindow()) return;
        if (visibility == View.VISIBLE && getWindowVisibility() == View.VISIBLE) scheduleFromStart();
        else cancelMarquee();
    }

    @Override protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (handler == null || !isAttachedToWindow()) return;
        if (visibility == View.VISIBLE && getVisibility() == View.VISIBLE) scheduleFromStart();
        else cancelMarquee();
    }

    @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        if (w != oldw) scheduleFromStart();
    }

    @Override public void setText(CharSequence text, BufferType type) {
        CharSequence safe = text == null ? "" : text;
        if (!SlowMarqueePolicy.contentChanged(getText(), safe)) return;
        super.setText(safe, type);
        if (handler != null) scheduleFromStart();
    }

    /** Item identity may change while its displayed title stays identical. */
    void restartForItem() { scheduleFromStart(); }

    private void scheduleFromStart() {
        cancelMarquee();
        scrollTo(0, 0);
        if (!canScroll()) return;
        scheduledToken = schedule.arm();
        handler.postDelayed(restart, HOLD_MS);
    }

    private boolean canScroll() {
        return isAttachedToWindow() && getWindowVisibility() == View.VISIBLE && isShown();
    }

    private void startMarquee(int token) {
        if (!schedule.accepts(token) || !canScroll()) return;
        int available = Math.max(0, getWidth() - getPaddingLeft() - getPaddingRight());
        // Use the same shaped line as MetadataFadeRow, including transformed text.
        if (getLayout() == null || getLayout().getLineCount() == 0) return;
        int content = (int) Math.ceil(getLayout().getLineWidth(0));
        if (!SlowMarqueePolicy.shouldAnimate(content, available, isShown())) return;
        int overflow = SlowMarqueePolicy.overflowPx(content, available);
        float pxPerSecond = SPEED_DP_PER_SECOND * getResources().getDisplayMetrics().density;
        long duration = Math.max(3500L,
                Math.min(30000L, (long) (overflow / pxPerSecond * 1000f)));
        new Sweep(token, overflow, ValueAnimator.areAnimatorsEnabled() ? duration : 0L).run();
    }

    /** Schedule visible pixel changes against one uptime origin. A late UI callback
     * goes straight to the current position instead of replaying missed pixels. */
    private final class Sweep implements Runnable {
        private final int token;
        private final int end;
        private final long duration;
        private final long started = SystemClock.uptimeMillis();
        private boolean holdingEnd;

        Sweep(int token, int end, long duration) {
            this.token = token;
            this.end = end;
            this.duration = duration;
        }

        @Override public void run() {
            if (!schedule.accepts(token) || !canScroll()) return;
            if (holdingEnd) {
                scrollTo(0, 0);
                if (schedule.accepts(token)) handler.postDelayed(restart, HOLD_MS);
                return;
            }
            long elapsed = SystemClock.uptimeMillis() - started;
            int x = elapsed >= duration ? end : (int) (elapsed * end / duration);
            if (getScrollX() != x) scrollTo(x, 0);
            if (!schedule.accepts(token)) return;
            if (x == end) {
                holdingEnd = true;
                handler.postDelayed(this, HOLD_MS);
                return;
            }
            // Round up to the first millisecond on which the next pixel is visible.
            // Bound work for very long titles whose travel is capped at 30 seconds.
            long next = ((x + 1L) * duration + end - 1) / end;
            handler.postDelayed(this, Math.min(duration - elapsed, Math.max(16L, next - elapsed)));
        }
    }

    private void cancelMarquee() {
        handler.removeCallbacksAndMessages(null);
        schedule.cancel();
        scheduledToken = 0;
    }
}
