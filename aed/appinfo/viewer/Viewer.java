// 原厂 CarSettingActivity 完成页面跳转、应用筛选和列表渲染，宿主只允许查看应用信息
package me.i95.mib3simulator.appinfo;

import android.content.Intent;
import android.content.res.AssetManager;
import android.content.res.Resources;
import android.os.Bundle;
import android.provider.Settings;
import android.util.Log;
import android.view.View;
import android.widget.Toast;

import com.android.car.settings.common.BaseFragment;
import com.android.car.settings.common.CarSettingActivity;

public final class Viewer extends CarSettingActivity {
    @Override public ClassLoader getClassLoader() { return getClass().getClassLoader(); }
    @Override public Resources getResources() { return Archive.settings; }
    @Override public AssetManager getAssets() { return Archive.settings.getAssets(); }

    @Override public void setTheme(int theme) {
        super.setTheme(Archive.id("style", "CarSettingTheme"));
    }

    @Override protected void onCreate(Bundle state) {
        // 清除外部 Intent 的附加指令，只走原厂 handleDeeplink 的应用列表分支
        setIntent(new Intent(Settings.ACTION_MANAGE_APPLICATIONS_SETTINGS));
        super.onCreate(state);
    }

    @Override public void onNewIntent(Intent intent) {
        // 外部以 SINGLE_TOP 重用窗口时也只允许这一页
        super.onNewIntent(new Intent(Settings.ACTION_MANAGE_APPLICATIONS_SETTINGS));
    }

    @Override public void launchFragment(BaseFragment fragment) {
        String name = fragment.getClass().getName();
        if ("com.android.car.settings.applications.ApplicationSettingsFragment".equals(name)) {
            Log.i("AED-Info", "0412 " + name);
            super.launchFragment(fragment);
        } else if (!"com.android.car.settings.home.HomepageFragment".equals(name)) {
            Toast.makeText(this, "模拟器仅供查看，应用管理需要完整原厂系统", Toast.LENGTH_SHORT).show();
        }
    }

    @Override public void onPostResume() {
        super.onPostResume();
        // 原厂左上角默认返回完整车载设置首页，本机只运行列表
        View back = findViewById(Archive.id("id", "action_bar_icon_container"));
        if (back != null) back.setOnClickListener(view -> finish());
        View list = findViewById(Archive.id("id", "list"));
        if (list != null) Log.i("AED-Info", "0412 " + list.getClass().getName());
    }

    @Override public void onBackPressed() { finish(); }
}
