// 专用 Android 模拟器上的空车辆配置，不声明权限，不接触车辆、账号或任何持久数据
package me.i95.mib3simulator.emptyconfig;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Build;

public final class EmptyConfig extends ContentProvider {
    @Override
    public boolean onCreate() {
        if (!"userdebug".equals(Build.TYPE)
                || !("ranchu".equals(Build.HARDWARE) || "goldfish".equals(Build.HARDWARE))) {
            throw new IllegalStateException("空车辆配置仅供 Android 开发模拟器使用");
        }
        return true;
    }

    @Override
    public Cursor query(Uri uri, String[] columns, String selection, String[] args, String order) {
        String path = uri.getPath();
        if (!"/coding".equals(path) && !"/capability".equals(path)) {
            throw new IllegalArgumentException("未知测试配置类型");
        }
        // 固定零行，缺省值完全由原厂应用决定
        String prefix = path.substring(1);
        return new MatrixCursor(columns == null
                ? new String[]{prefix + "_key", prefix + "_value"} : columns);
    }

    @Override
    public String getType(Uri uri) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("只读测试配置");
    }

    @Override
    public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException("只读测试配置");
    }

    @Override
    public int delete(Uri uri, String where, String[] args) {
        throw new UnsupportedOperationException("只读测试配置");
    }
}
