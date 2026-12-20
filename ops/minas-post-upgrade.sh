#!/bin/sh
# minas-post-upgrade.sh — 小米 NAS 固件升级后拉起自定义 unit 并复核（幂等）
#
# 用法: sh minas-post-upgrade.sh [-u units-file] [-w seconds]
#   -u FILE     unit 清单（每行一个 unit，忽略空行与 # 注释），默认 /data/minas-upgrade-units.txt
#   -w SECONDS  启动后等待再复核的秒数，默认 5
#
# 只做一件事：把清单里 inactive 的 unit 用 systemctl start 拉起，然后逐个复核状态。
# 已 active 的不动；清单里不存在的 unit 记为失败。不写文件、不改 unit 配置。
# 退出码 0 = 复核全部 active，1 = 仍有非 active，2 = 参数/环境错误。
set -u

UNITS_FILE=/data/minas-upgrade-units.txt
WAIT=5
while [ $# -gt 0 ]; do
    case "$1" in
        -u)
            [ $# -ge 2 ] || { echo "缺少 -u 的参数" >&2; exit 2; }
            UNITS_FILE=$2
            shift 2
            ;;
        -w)
            [ $# -ge 2 ] || { echo "缺少 -w 的参数" >&2; exit 2; }
            WAIT=$2
            shift 2
            ;;
        -h|--help)
            awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"
            exit 0
            ;;
        *)
            echo "未知参数: $1" >&2
            exit 2
            ;;
    esac
done

if [ "$(id -u)" != "0" ]; then
    echo "需要以 root 运行" >&2
    exit 2
fi
if [ ! -f "$UNITS_FILE" ]; then
    echo "找不到 unit 清单: $UNITS_FILE" >&2
    echo "创建示例（每行一个 unit）:" >&2
    echo "  printf '%s\n' dropbear-remote.service minas-root-shell.service > $UNITS_FILE" >&2
    exit 2
fi

clean_line() {
    printf '%s' "$1" | tr -d '\r' | sed 's/#.*//; s/^[[:space:]]*//; s/[[:space:]]*$//'
}

echo "== 启动 =="
started=""
already=0
missing=""
total=0
while IFS= read -r line; do
    unit=$(clean_line "$line")
    [ -n "$unit" ] || continue
    total=$((total + 1))
    if systemctl is-active --quiet "$unit" 2>/dev/null; then
        already=$((already + 1))
        continue
    fi
    if ! systemctl cat "$unit" >/dev/null 2>&1; then
        missing="$missing $unit"
        continue
    fi
    if systemctl start "$unit" 2>/dev/null; then
        started="$started $unit"
        echo "  start: $unit"
    else
        missing="$missing $unit(启动失败)"
        echo "  FAIL:  $unit 启动失败"
    fi
done < "$UNITS_FILE"

echo "清单 $UNITS_FILE: 共 $total 个；原本 active $already 个；本次启动 $(printf '%s' "$started" | wc -w | tr -d ' ') 个"
[ -z "$missing" ] || echo "未启动:${missing}"
[ -n "$started" ] && sleep "$WAIT"

echo "== 复核 =="
bad=0
while IFS= read -r line; do
    unit=$(clean_line "$line")
    [ -n "$unit" ] || continue
    state=$(systemctl is-active "$unit" 2>/dev/null || true)
    if [ "$state" = "active" ]; then
        printf '  %-44s %s\n' "$unit" "$state"
    else
        printf '  %-44s %s\n' "$unit" "${state:-unknown}"
        bad=$((bad + 1))
    fi
done < "$UNITS_FILE"

echo "----------------------------------------"
if [ "$bad" -eq 0 ]; then
    echo "结果: 全部 active"
    exit 0
fi
echo "结果: $bad 个未 active —— 用 systemctl status <unit> -n 30 --no-pager 查看原因"
exit 1
