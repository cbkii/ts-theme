package com.cbkii.ts18launcher;

import android.animation.ValueAnimator;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.AttributeSet;
import android.view.View;
import android.view.animation.LinearInterpolator;
import android.widget.TextView;

/** Endless low-speed marquee with five-second readable holds at both ends. */
final class SlowMarqueeTextView extends TextView {
    static final long HOLD_MS = 5000L;
    private static final float SPEED_DP_PER_SECOND = 24f;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final SlowMarqueeSchedule schedule = new SlowMarqueeSchedule();
    private int scheduledToken;
    private final Runnable restart = () -> startMarquee(scheduledToken);
    private ValueAnimator animator;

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
        if (!isAttachedToWindow() || getVisibility() != View.VISIBLE
                || getWindowVisibility() != View.VISIBLE) return;
        scheduledToken = schedule.arm();
        handler.postDelayed(restart, HOLD_MS);
    }

    private void startMarquee(int token) {
        if (!schedule.accepts(token)) return;
        int available = Math.max(0, getWidth() - getPaddingLeft() - getPaddingRight());
        // Use the same shaped line as MetadataFadeRow, including transformed text.
        if (getLayout() == null || getLayout().getLineCount() == 0) return;
        int content = (int) Math.ceil(getLayout().getLineWidth(0));
        if (!SlowMarqueePolicy.shouldAnimate(content, available, isShown())) return;
        int overflow = SlowMarqueePolicy.overflowPx(content, available);
        float pxPerSecond = SPEED_DP_PER_SECOND * getResources().getDisplayMetrics().density;
        long duration = Math.max(3500L,
                Math.min(30000L, (long) (overflow / pxPerSecond * 1000f)));
        ValueAnimator next = ValueAnimator.ofInt(0, overflow);
        animator = next;
        next.setInterpolator(new LinearInterpolator());
        next.setDuration(duration);
        next.addUpdateListener(value -> scrollTo((Integer) value.getAnimatedValue(), 0));
        next.addListener(new android.animation.AnimatorListenerAdapter() {
            @Override public void onAnimationEnd(android.animation.Animator animation) {
                if (animator != next || !schedule.accepts(token)) return;
                handler.postDelayed(() -> {
                    if (animator != next || !schedule.accepts(token)) return;
                    scrollTo(0, 0);
                    animator = null;
                    if (isShown()) handler.postDelayed(restart, HOLD_MS);
                }, HOLD_MS);
            }
        });
        next.start();
    }

    private void cancelMarquee() {
        handler.removeCallbacksAndMessages(null);
        schedule.cancel();
        scheduledToken = 0;
        ValueAnimator old = animator;
        animator = null;
        if (old != null) old.cancel();
    }
}
