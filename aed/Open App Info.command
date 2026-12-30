#!/bin/zsh -f
# 仅请求打开已安装的原厂应用信息宿主，不切换模拟器用户
umask 077
python3 -B "${0:A:h}/open_oem.py" app-info
result=$?
if [[ $result != 0 && -t 0 ]]; then
    read -rk 1 '?按任意键关闭终端'
fi
exit $result
