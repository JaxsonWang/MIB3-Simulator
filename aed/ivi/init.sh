#!/vm/sh
# 此脚本是只在临时内存盘运行的 PID 1，OEM 程序各自以固件中对应的普通用户启动
set -e
[ "$$" = 1 ] || exit 1
b=/vm/busybox
export PATH=/vm:/bin:/usr/bin
$b mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
trap 'echo "LAB init-error"; /vm/busybox poweroff -f' EXIT
$b mount -t proc proc /proc
$b mount -t sysfs sysfs /sys
$b mkdir -p /dev/shm /dev/socket /var/log/crashlogs /data/vendor/remotetouch
$b mount -t tmpfs tmpfs /dev/shm
$b chmod 1777 /tmp /sysroot/tmp /dev/shm
$b insmod /vm/evdev.ko
$b insmod /vm/uinput.ko
$b insmod /vm/binder_linux.ko devices=hwbinder
$b chown 1000:1000 /dev/hwbinder /dev/uinput /data/vendor/remotetouch
$b chmod 0600 /dev/hwbinder /dev/uinput
$b chmod 0770 /data/vendor/remotetouch
# 各域的固件地址只加到一次性 guest 的 lo，既无网卡也无宿主转发
[ "$($b ls /sys/class/net)" = lo ]
$b ip link set lo up
for ip in 10.0.0.130 10.0.0.131 172.16.248.248 172.16.248.222; do
    $b ip addr add "$ip/32" dev lo
done
echo "LAB loopback"
export IPL_CONFIG_DIR=/etc/eso IPL_CONFIG_FILE_POPUPCONF=popupmanager
export OEM=AU PROJECT=MIB3H REGION=AS HMI_TYPE=G4x CHIP_VENDOR=SAMSUNG BUILD_MODE=production
$b hostname mib3h-ivi
ulimit -c 0
for d in dev sys proc vm; do
    $b mount --bind /$d /sysroot/$d
done

# 进程输出留在临时客机，避免固件日志随控制台输出到宿主
run_linux() {
    root=$1
    user=$2
    shift 2
    $b chroot "$root" /vm/busybox su -s /vm/sh "$user" \
        -c "export LD_LIBRARY_PATH=/lib; exec /usr/bin/$*" >"/tmp/$user.log" 2>&1 &
}
run_aed() {
    # 0412 服务的 system 对应数值 UID/GID 1000，4420 本地账户中同一数值名为 mib
    name=${1##*/}
    $b su -s /vm/sh mib \
        -c "export IPL_CONFIG_DIR=/vendor/etc/eso LD_LIBRARY_PATH=/vendor/lib64:/system/lib64; exec /vendor/bin/$*" >"/tmp/aed-$name.log" 2>&1 &
}

/vm/observe log &
run_linux /sysroot broker broker
run_aed broker
$b sleep 1
run_linux /sysroot displaymgr mcp_displaymanager
run_linux /sysroot hid mcp_touchserver
run_linux /sysroot inputmgr mcp_inputmanager
run_linux /sysroot viwibridge mcp_viwibridge
run_linux / viwi viwi_registry
run_linux / commfwrd comm_forwarder_rstp_host --tcp
run_linux / asterix asterix
$b sleep 1
run_aed comm_forwarder_rstp_remote --tcp
$b sleep 1
run_aed hw/vendor.elektrobit.hardware.remotetouch@1.0-service-aed ASI
run_linux /sysroot mib mcp_input_hmi_test

# 只在无网内存盘发送固定的 TargetTouchEmu 滑动，不读取宿主输入或接受可变目标
$b sleep 3
[ "$($b ls /sys/class/net)" = lo ]
(
    $b printf 'postEvent,0,10902,610,350,1,\000'
    $b sleep 0.1
    $b printf 'postEvent,0,10903,630,350,1,\000'
    $b sleep 0.1
    $b printf 'postEvent,0,10904,640,350,0,\000'
    $b sleep 0.3
) | $b timeout 2 $b nc 127.0.0.1 12346 >/dev/null || echo 'LAB touch-send-error'
$b sleep 19
/vm/observe
# 按原厂解析日志逐条核对，不能把写入 socket 或触摸源的解析当成下游投递
$b awk '
    /Got a new connection from TargetTouchEmu/ { source = 1 }
    /events from emulator: display 0, pos : 610, 350$/ && source { first = 1 }
    /events from emulator: display 0, pos : 630, 350$/ && first { nextPoint = 1 }
    /events from emulator: display 0, pos : 640, 350$/ && nextPoint { print "LAB touch-sequence"; exit }
' /tmp/hid.log
if $b grep -Eq 'got event at displayID 0, pos \((610|630|640), 350\)' /tmp/mib.log; then
    echo 'LAB hmi-event'
elif $b grep -q 'Waiting for connection to hid service' /tmp/mib.log &&
        ! $b grep -q 'Connection established!' /tmp/mib.log; then
    echo 'LAB hmi-wait'
fi
$b grep -q 'Open tee-crypt driver failed' /tmp/asterix.log && echo "LAB tee-missing"
$b grep -q 'HDCPWrapper::setup.*failed' /tmp/asterix.log && echo "LAB hdcp-failed"
$b grep -q 'no communication with AED' /tmp/asterix.log && echo "LAB video-no-peer"
$b grep -q 'RSC persistence not alive yet' /tmp/displaymgr.log && echo "LAB rsc-wait"
$b grep -q "destination='395' info='established'" /tmp/broker.log && echo "LAB input-broker"
$b grep -q "destination='350' info='established'" /tmp/broker.log && echo "LAB mcp-broker"
$b grep -q "destination='398' info='established'" /tmp/broker.log && echo "LAB display-broker"
for role in host remote; do
    if [ "$role" = host ]; then
        log=/tmp/commfwrd.log
    else
        log=/tmp/aed-comm_forwarder_rstp_remote.log
    fi
    $b grep -q 'rstpTransportInitAcknowledged.*ack=yes' "$log" && echo "LAB $role-ack"
    $b grep -q 'rstpWatchdogReceived.*ALIVE RECEIVED' "$log" && echo "LAB $role-alive"
done
echo "LAB end"
trap - EXIT
$b poweroff -f
