// 原厂图标只发出 startActivity，转为固定菜单事件后立即退出，不接管渲染或持有页面
package me.i95.mib3simulator.link;

import android.app.Activity;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;

public final class MmiActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Intent intent = getIntent();
        String id = Routes.menuId(intent.getDataString());
        if ("userdebug".equals(Build.TYPE) && "ranchu".equals(Build.HARDWARE)
                && Intent.ACTION_VIEW.equals(intent.getAction()) && id != null) {
            sendBroadcast(new Intent(Routes.OPEN).setPackage(Routes.DESKTOP).putExtra("id", id));
        }
        finish();
        overridePendingTransition(0, 0);
    }
}
