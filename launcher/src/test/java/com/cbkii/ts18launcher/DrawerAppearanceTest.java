package com.cbkii.ts18launcher;

import static org.junit.Assert.*;
import static org.robolectric.util.ReflectionHelpers.getField;
import static org.robolectric.util.ReflectionHelpers.setField;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.ColorDrawable;
import android.util.LruCache;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.GridView;
import android.widget.ImageView;

import java.util.Collections;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowActivity;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 29, application = Application.class)
@LooperMode(LooperMode.Mode.PAUSED)
public class DrawerAppearanceTest {
    private static final String TARGET = "com.example.player/.MusicAlias";

    @Test public void identicalCachedIconSkipsRebindingButReplacedPreviewIsRestored() {
        Context app = RuntimeEnvironment.getApplication();
        AppCatalog catalog = AppCatalog.get(app);
        ImageView view = new ImageView(app);
        LruCache<String, Bitmap> cache = getField(catalog, "icons");
        String key = "com.example.player:0:0:" + TARGET + ":48";
        Bitmap icon = Bitmap.createBitmap(48, 48, Bitmap.Config.ARGB_8888);
        cache.put(key, icon);
        catalog.bindIcon(view, TARGET, 48);
        BitmapDrawable first = (BitmapDrawable) view.getDrawable();
        assertSame(icon, first.getBitmap());
        for (int i = 0; i < 100; ++i) catalog.bindIcon(view, TARGET, 48);
        assertSame(first, view.getDrawable());
        view.setImageDrawable(new ColorDrawable(0xff000000));
        catalog.bindIcon(view, TARGET, 48);
        assertSame(icon, ((BitmapDrawable) view.getDrawable()).getBitmap());
        Bitmap replacement = Bitmap.createBitmap(48, 48, Bitmap.Config.ARGB_8888);
        cache.put(key, replacement);
        catalog.bindIcon(view, TARGET, 48);
        assertSame(replacement, ((BitmapDrawable) view.getDrawable()).getBitmap());
    }

    @Test public void repeatedInsetsSettleAndRealResizeStillApplies() {
        FrameLayout host = new FrameLayout(RuntimeEnvironment.getApplication());
        View content = new View(host.getContext());
        host.addView(content);
        Ts18SafeArea.apply(content, 800, 480);
        ViewGroup.LayoutParams initial = content.getLayoutParams();
        assertEquals(800, initial.width);
        for (int i = 0; i < 100; i++) {
            Ts18SafeArea.apply(content, 800, 480);
            assertSame(initial, content.getLayoutParams());
        }
        Ts18SafeArea.apply(content, 720, 450);
        assertEquals(720, content.getLayoutParams().width);
        assertEquals(450, content.getLayoutParams().height);
        host.removeView(content);
        Ts18SafeArea.apply(content, 800, 480);
        assertEquals(720, content.getLayoutParams().width);
    }

    @Test public void dayDrawerSurvivesAppInfoWithoutReopeningOrLosingItsQuery() {
        Context app = RuntimeEnvironment.getApplication();
        LauncherPrefs.setAppearanceMode(app, LauncherPrefs.APPEARANCE_DAY);
        AppCatalog.Entry entry = new AppCatalog.Entry(
                "com.example.player", "com.example.player.MusicAlias", "Music player", TARGET);
        setField(AppCatalog.get(app), "snapshot", Collections.singletonList(entry));
        try (ActivityController<AppDrawerActivity> controller =
                     Robolectric.buildActivity(AppDrawerActivity.class).setup()) {
            AppDrawerActivity activity = controller.get();
            AppDrawerPanel panel = getField(activity, "fullPage");
            assertEquals(activity.getColor(R.color.ui_high_black),
                    ((ColorDrawable) panel.getBackground()).getColor());
            EditText search = getField(panel, "search");
            GridView grid = getField(panel, "grid");
            search.setText("player");
            assertEquals(1, grid.getAdapter().getCount());
            assertTrue(grid.getOnItemLongClickListener().onItemLongClick(grid, null, 0, 0));
            ShadowActivity shadow = Shadow.extract(activity);
            Intent opened = shadow.getNextStartedActivity();
            assertEquals(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, opened.getAction());
            assertEquals("package:com.example.player", opened.getDataString());
            controller.pause().stop().restart().start().resume();
            assertFalse(activity.isFinishing());
            assertTrue(panel.isOpen());
            assertEquals("player", search.getText().toString());
            assertSame(entry, grid.getAdapter().getItem(0));
        }
    }

    @Test public void autoPreviewsKeepTheChosenComponentAndItsOriginalColours() {
        try (ActivityController<SettingsActivity> controller =
                     Robolectric.buildActivity(SettingsActivity.class).create()) {
            SettingsActivity activity = controller.get();
            LauncherPrefs.setPackage(activity, LauncherPrefs.QUICK_KEYS[0], TARGET);
            // Day is the case a white glyph cannot survive. Fix it so the clock cannot choose.
            LauncherPrefs.setAppearanceMode(activity, LauncherPrefs.APPEARANCE_DAY);
            int glyph = AutomotiveUi.color(activity, R.color.ui_icon);
            assertEquals(activity.getColor(R.color.ui_high_text), glyph);
            // The target is not installed here, so its white placeholder remains. It must
            // follow the appearance instead of vanishing on a light surface.
            ShortcutEditorView editor = new ShortcutEditorView(activity, false, 0, () -> {});
            assertEquals(2, boundPreviews(editor, glyph));
            // A delivered app icon keeps its own colours.
            LruCache<String, Bitmap> cache = getField(AppCatalog.get(activity), "icons");
            for (String key : boundKeys(editor, new java.util.LinkedHashSet<>()))
                cache.put(key, Bitmap.createBitmap(48, 48, Bitmap.Config.ARGB_8888));
            ShortcutEditorView loaded = new ShortcutEditorView(activity, false, 0, () -> {});
            assertEquals(2, boundPreviews(loaded, glyph));
            assertEquals(2, deliveredIcons(loaded));
            UiPersonalizationPrefs.setQuickIcon(activity, 0, SlotIconCatalog.VALUES[1]);
            ShortcutEditorView custom = new ShortcutEditorView(activity, false, 0, () -> {});
            assertEquals(1, boundPreviews(custom, glyph));
            assertEquals(1, tintedResources(custom));
            assertEquals(TARGET, LauncherPrefs.packageFor(activity, LauncherPrefs.QUICK_KEYS[0]));
        }
    }

    private static int tintedResources(View view) {
        if (view instanceof ImageView && view.getTag(R.id.catalog_icon_target) == null) {
            ImageView image = (ImageView) view;
            assertTrue(image.getDrawable() != null && image.getColorFilter() != null);
            return 1;
        }
        int count = 0;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); ++i) count += tintedResources(group.getChildAt(i));
        }
        return count;
    }

    private static int boundPreviews(View view, int glyph) {
        if (view instanceof ImageView && view.getTag(R.id.catalog_icon_target) instanceof String) {
            ImageView image = (ImageView) view;
            String key = (String) view.getTag(R.id.catalog_icon_target);
            assertTrue(key.contains(":" + TARGET + ":"));
            assertNull(image.getColorFilter());
            if (image.getDrawable() instanceof BitmapDrawable) assertNull(image.getImageTintList());
            else {
                assertNotNull("placeholder must follow the appearance", image.getImageTintList());
                assertEquals(glyph, image.getImageTintList().getDefaultColor());
            }
            return 1;
        }
        int count = 0;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); ++i) count += boundPreviews(group.getChildAt(i), glyph);
        }
        return count;
    }

    private static java.util.Set<String> boundKeys(View view, java.util.Set<String> keys) {
        if (view.getTag(R.id.catalog_icon_target) instanceof String)
            keys.add((String) view.getTag(R.id.catalog_icon_target));
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); ++i) boundKeys(group.getChildAt(i), keys);
        }
        return keys;
    }

    private static int deliveredIcons(View view) {
        int count = view instanceof ImageView && ((ImageView) view).getDrawable() instanceof BitmapDrawable
                && view.getTag(R.id.catalog_icon_target) instanceof String ? 1 : 0;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); ++i) count += deliveredIcons(group.getChildAt(i));
        }
        return count;
    }
}
