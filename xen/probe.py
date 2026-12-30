"""生成在原厂 initramfs 叠加层与 IVI 客机内运行的只读验证脚本"""

# preinit 仅利用原厂 busybox 与 util-linux 在进入 /wahrheit 前建立 /dev/xvdb 块节点与只读探针
PREINIT_SCRIPT = """#!/lab/sh
b=/lab/busybox
emit() {
    $b printf '\\nXENLAB %s\\n' "$1"
}

emit "preinit_start"
$b mkdir -p /lab/dev /lab/sys /lab/proc /lab/run
/lab/mount -n -t devtmpfs devtmpfs /lab/dev
/lab/mount -n -t sysfs sysfs /lab/sys
/lab/mount -n -t proc proc /lab/proc
/lab/mount -n -t tmpfs -o size=8M tmpfs /lab/run

# 将观察器依赖复制到独立 tmpfs 挂载点，避免 wahrheit 切根清理 initramfs 时删除
$b cp /lab/busybox /lab/run/busybox
$b chmod 0755 /lab/run/busybox
$b mkdir -p /lab/run/lib /lab/run/gpl/lib
$b cp /lib/ld-linux-aarch64.so.1 /lab/run/lib/
$b cp /gpl/lib/libc.so.6 /gpl/lib/libm.so.6 /lab/run/gpl/lib/

# 等待只读 opt_ivi (/dev/vdc) 就绪后在单例 devtmpfs 中建立 /dev/xvdb，供原厂 05_part_by_name 与 32_mount 使用
i=0
while [ "$i" -lt 50 ] && [ ! -r /lab/sys/block/vdc/dev ]; do
    $b usleep 100000
    i=$((i + 1))
done
if [ -r /lab/sys/block/vdc/dev ]; then
    devnum=$($b cat /lab/sys/block/vdc/dev)
    maj=${devnum%:*}
    min=${devnum#*:}
    $b mknod /lab/dev/xvdb b "$maj" "$min"
    $b chmod 0600 /lab/dev/xvdb
    emit "preinit_xvdb_ok $maj:$min"
else
    emit "preinit_xvdb_missing"
fi

$b cp /lab/probe.sh /lab/dev/.xenlab_probe.sh
$b chmod 0700 /lab/dev/.xenlab_probe.sh

/lab/umount -n /lab/sys
/lab/umount -n /lab/dev
# 卸载完成后再将 tmpfs 副本绑定覆盖 /lib 与 /gpl，保留 libmount 供前面的 umount 使用
/lab/mount -n --bind /lab/run/lib /lib
/lab/mount -n --bind /lab/run/gpl /gpl
# 供非交互后台子进程打开标准输入，随后会被 wahrheit 挂载的 devtmpfs 覆盖
$b mknod /dev/null c 1 3

(
    rb=/lab/run/busybox
    cd /lab/proc || exit 1
    k=0
    while [ "$k" -lt 300 ]; do
        if [ -r ./1/root/etc/fstab ] && [ -r ./1/root/dev/.xenlab_probe.sh ]; then
            exec $rb chroot ./1/root /bin/sh /dev/.xenlab_probe.sh
        fi
        $rb usleep 200000
        k=$((k + 1))
    done
    $rb printf '\\nXENLAB watcher_timeout\\n'
) &

exec /wahrheit
"""

# probe.sh 在真实 IVI 根文件系统内执行 M1/M2/M3 只读验证，不输出敏感日志或修改原厂镜像
PROBE_SCRIPT = """#!/bin/sh
emit() {
    printf '\\nXENLAB %s\\n' "$1"
}

find_exe_pid() {
    target="$1"
    # Linux /proc/<pid>/comm 最多 15 字符，先用内建 read 零开销初筛，再校验 /proc/<pid>/exe 真实路径
    base15=$(printf '%.15s' "${target##*/}")
    for p in /proc/[0-9]*; do
        [ -r "$p/comm" ] || continue
        read comm < "$p/comm" 2>/dev/null || continue
        [ "$comm" = "$base15" ] || continue
        exe=$(/usr/bin/readlink "$p/exe" 2>/dev/null) || continue
        if [ "$exe" = "$target" ]; then
            echo "${p#/proc/}"
            return 0
        fi
    done
    return 1
}

same_exe_alive() {
    pid="$1"
    target="$2"
    [ -n "$pid" ] && [ "$(/usr/bin/readlink "/proc/$pid/exe" 2>/dev/null)" = "$target" ]
}

check_ro_dm_mount() {
    mp="$1"
    fs="$2"
    tag="$3"
    if /usr/bin/awk -v mp="$mp" -v fs="$fs" '
        $1 ~ /^\\/dev\\/dm-[0-9]+$/ && $2 == mp && $3 == fs && ("," $4 ",") ~ /,ro,/ { found = 1 }
        END { exit !found }
    ' /proc/mounts; then
        emit "$tag"
    fi
}

emit "probe_started"

# 先等待 10_mount 将 tmpfs 挂载到 /tmp，避免 waitfor 在旧只读 /tmp 上监听导致漏事件
t=0
while [ "$t" -lt 40 ]; do
    if /usr/bin/awk '$2 == "/tmp" && $3 == "tmpfs" { found = 1 } END { exit !found }' /proc/mounts; then
        break
    fi
    /bin/sleep 1
    t=$((t + 1))
done

# 等待 50_network 完成 nftables 初始化并保留等待结果的独立诊断标记
if /bin/waitfor -t 60 /tmp/nft_initialized >/dev/null 2>&1; then
    emit "nft_wait_ok"
else
    emit "nft_wait_timeout"
fi

if [ -r /etc/rc.d/23_path_env ]; then
    . /etc/rc.d/23_path_env
fi

# 等待 /sbin/init 完成全部 rc.d 阶段并启动真实的 /usr/sbin/challenge
i=0
while [ "$i" -lt 180 ]; do
    if find_exe_pid /usr/sbin/challenge >/dev/null; then
        emit "challenge_exe_ok"
        break
    fi
    /bin/usleep 500000
    i=$((i + 1))
done

/bin/waitfor -t 20 /tmp/opt_mounted >/dev/null 2>&1 || true

# M1 与 M2 实际设备来源 (/dev/dm-*)、文件系统类型与 ro 属性核对
check_ro_dm_mount "/" "tffs" "mount_root_ok"
check_ro_dm_mount "/gpl" "ext4" "mount_gpl_ok"
check_ro_dm_mount "/opt" "tffs" "mount_opt_ok"

# 完整读取 index.html 到临时文件，同时核对读取命令退出码与实际读取字节数等于原文件长度
if [ -f /opt/hmi/ui/app/index.html ] && [ -r /opt/hmi/ui/app/index.html ]; then
    if /bin/cat /opt/hmi/ui/app/index.html >/tmp/xenlab_index.html 2>/dev/null; then
        expected_sz=$(/bin/stat -c %s /opt/hmi/ui/app/index.html 2>/dev/null || echo 0)
        actual_sz=$(/bin/stat -c %s /tmp/xenlab_index.html 2>/dev/null || echo 0)
        if [ "$expected_sz" -gt 0 ] && [ "$actual_sz" = "$expected_sz" ]; then
            emit "opt_index_ok bytes=$actual_sz"
        fi
    fi
fi

# 经原厂 wahrheit 校验并只读挂载第 4 张盘上的 hmi_ui_res.img
if /sbin/wahrheit /dev/vdd /mnt/hmi_ui_res >/dev/null 2>&1; then
    check_ro_dm_mount "/mnt/hmi_ui_res" "tffs" "mount_ui_res_ok"
fi

# 核对 4 条 HMI 资源软链目标与目录可读性，口径与 hmi/firmware.py 一致
for dir in esel i18n icons decorators; do
    link_path="/opt/hmi/ui/app/$dir"
    if [ -L "$link_path" ] && [ "$(/usr/bin/readlink "$link_path" 2>/dev/null)" = "/mnt/hmi_ui_res/$dir" ] && [ -d "$link_path" ]; then
        cnt=$(/bin/ls "$link_path" 2>/dev/null | /usr/bin/wc -l)
        if [ "$cnt" -gt 0 ]; then
            emit "ui_link_ok $dir"
        fi
    fi
done

# M3 在完成基础挂载验证后再拉起无网回环 broker 与 viwi_registry，避免单核 TCG 提前拉起全部车机后台服务造成饥饿
SM_PID=$(find_exe_pid /usr/bin/servicemgrmibhigh || true)
[ -n "$SM_PID" ] && emit "servicemgr_running"

BRK_PID=""
VIWI_PID=""
/sbin/ip link set lo up 2>/dev/null || true
/sbin/ip addr add 10.0.0.130/32 dev lo 2>/dev/null || true
/sbin/ip addr add 10.0.0.131/32 dev lo 2>/dev/null || true
if [ "$(/bin/ls /sys/class/net 2>/dev/null)" = "lo" ]; then
    emit "loopback_only"
    /bin/su -s /bin/sh broker -c "export IPL_CONFIG_DIR=/etc/eso; exec /usr/bin/broker" >/tmp/xenlab_broker.log 2>&1 &
    bwait=0
    while [ "$bwait" -lt 30 ]; do
        if /usr/bin/awk '$2 ~ /:526C$/ && $4 == "0A" { found = 1 } END { exit !found }' /proc/net/tcp 2>/dev/null; then
            BRK_PID=$(find_exe_pid /usr/bin/broker || true)
            [ -n "$BRK_PID" ] && emit "broker_running"
            break
        fi
        /bin/usleep 500000
        bwait=$((bwait + 1))
    done

    VIWI_PID=$(find_exe_pid /usr/bin/viwi_registry || true)
    if [ -z "$VIWI_PID" ]; then
        /bin/su -s /bin/sh viwi -c ". /etc/rc.d/23_path_env; exec /usr/bin/viwi_registry" >/tmp/xenlab_viwi.log 2>&1 &
    fi

    # 仅匹配本地地址端口 14714 (0x397A) 且处于 TCP_LISTEN (0A) 状态
    k=0
    while [ "$k" -lt 40 ]; do
        if /usr/bin/awk '$2 ~ /:397A$/ && $4 == "0A" { found = 1 } END { exit !found }' /proc/net/tcp /proc/net/tcp6 2>/dev/null; then
            VIWI_PID=$(find_exe_pid /usr/bin/viwi_registry || true)
            [ -n "$VIWI_PID" ] && emit "viwi_listen_ok"
            break
        fi
        /bin/usleep 500000
        k=$((k + 1))
    done

    # 显式检查 nc 返回码，严格分离 HTTP 头/体并核对 Content-Length，正文交由宿主 json.loads 真实解析
    if printf 'GET / HTTP/1.1\\r\\nHost: 127.0.0.1:14714\\r\\nConnection: close\\r\\n\\r\\n' \\
        | /usr/bin/nc -w 3 127.0.0.1 14714 >/tmp/xenlab_viwi_http.txt 2>/dev/null; then
        if /usr/bin/awk '
            BEGIN { body = 0; status_ok = 0; cl = -1 }
            !body {
                line = $0
                sub(/\\r$/, "", line)
                if (NR == 1) {
                    if (line ~ /^HTTP\\/1\\.[01] 200 /) status_ok = 1
                    next
                }
                if (line == "") {
                    body = 1
                    next
                }
                lower = tolower(line)
                if (lower ~ /^content-length:[[:space:]]*[0-9]+[[:space:]]*$/) {
                    sub(/^content-length:[[:space:]]*/, "", lower)
                    sub(/[[:space:]]*$/, "", lower)
                    cl = lower + 0
                }
                next
            }
            body {
                print $0 > "/tmp/xenlab_viwi_body.txt"
            }
            END {
                if (status_ok && body) {
                    print cl > "/tmp/xenlab_viwi_cl.txt"
                    exit 0
                }
                exit 1
            }
        ' /tmp/xenlab_viwi_http.txt; then
            cl=$(/bin/cat /tmp/xenlab_viwi_cl.txt 2>/dev/null || echo -1)
            body_sz=$(/bin/stat -c %s /tmp/xenlab_viwi_body.txt 2>/dev/null || echo 0)
            # awk print 会在末尾追加换行符，与无尾部换行的 Content-Length 允许差 1 字节
            cl_ok=1
            if [ "$cl" -ge 0 ]; then
                cl_plus=$((cl + 1))
                if [ "$body_sz" != "$cl" ] && [ "$body_sz" != "$cl_plus" ]; then
                    cl_ok=0
                fi
            fi
            if [ "$cl_ok" = "1" ] && [ "$body_sz" -gt 0 ] && [ "$body_sz" -le 4096 ]; then
                compact=$(/usr/bin/tr -d '\\r\\n' < /tmp/xenlab_viwi_body.txt 2>/dev/null)
                emit "viwi_http_body $compact"
            fi
        fi
    fi
fi

# 复核同一 PID 的核心服务在验证全过程持续存活
same_exe_alive "$SM_PID" /usr/bin/servicemgrmibhigh && emit "servicemgr_alive"
same_exe_alive "$BRK_PID" /usr/bin/broker && emit "broker_alive"
same_exe_alive "$VIWI_PID" /usr/bin/viwi_registry && emit "viwi_alive"

emit "probe_done"
"""
