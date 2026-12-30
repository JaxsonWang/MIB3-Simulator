#!/bin/zsh -f
# 只向专用联动模拟器请求启动原包，不打开或重启模拟器
umask 077
python3 -B "${0:A:h}/open_oem.py" settings
result=$?
if [[ $result != 0 && -t 0 ]]; then
    read -rk 1 '?按任意键关闭终端'
fi
exit $result
