#!/system/bin/sh
# 仅在专用 AVD 临时目录启动原厂 broker 和本地 MCP 接收端，ADB 会话关闭时一起回收
set -eu
# 只接受启动器为本次联动创建的私有工作目录，不沿目录链接操作
work=${0%/*}
suffix=${work#/data/local/tmp/aed-0412.}
case "$suffix" in
    *[!a-zA-Z0-9]*) exit 1 ;;
esac
[ "${#suffix}" -eq 8 ] && [ "$0" = "/data/local/tmp/aed-0412.$suffix/session.sh" ] || exit 1
[ "$(getprop ro.kernel.qemu)" = 1 ] && [ "$(getprop ro.hardware)" = ranchu ] || exit 1
[ "$(getprop ro.build.type)" = userdebug ] && [ "$(getprop ro.build.version.sdk)" = 28 ] || exit 1
cd -P "$work"
[ "$PWD" = "$work" ] && [ "$(stat -c '%u:%a' .)" = "$(id -u):700" ] || exit 1
umask 077
broker=
receiver=
cleanup() {
    trap - EXIT
    trap '' HUP INT TERM
    touch done
    # 接收端先注销 RUDI 服务，再停止当前脚本创建的 broker
    count=0
    while [ -n "$receiver" ] && kill -0 "$receiver" 2>/dev/null && [ "$count" -lt 10 ]; do
        sleep 0.1
        count=$((count+1))
    done
    for pid in $receiver $broker; do
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    done
    # 只删除该会话推送或创建的文件，目录中若有其他内容，rmdir 会保留它
    rm -f ready done broker.log provider.log broker session.sh \
        libcomm.so libiplutil.so libosal.so libiplcommon.so libtracing.so
    rmdir "$work"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

export IPL_CONFIG_DIR=/system/usr/aed-comm-0412
export CLASSPATH="$IPL_CONFIG_DIR/asterix.jar:$IPL_CONFIG_DIR/ContextManager.apk:$IPL_CONFIG_DIR/de.esolutions.gateway.rsi.jar:/system/framework/aedcommonlib.jar"
chmod 0700 broker
LD_LIBRARY_PATH="$PWD" ./broker </dev/null >broker.log 2>&1 &
broker=$!
sleep 0.4
kill -0 "$broker" || exit 1

app_process /system/bin me.i95.mib3simulator.asterix.OemRuntime "$IPL_CONFIG_DIR" "$@" </dev/null >provider.log 2>&1 &
receiver=$!
attempts=0
while ! grep -q '^MCP_READY$' provider.log; do
    kill -0 "$receiver" 2>/dev/null || exit 1
    attempts=$((attempts+1))
    [ "$attempts" -lt 120 ] || exit 1
    sleep 0.1
done
touch ready

# 宿主定期写入换行符，终端退出或通信中断都会结束本次会话
while read -r heartbeat; do
    kill -0 "$broker" "$receiver" || exit 1
done
