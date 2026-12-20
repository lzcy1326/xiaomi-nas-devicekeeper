# 小米 NAS 固件升级与 root 恢复实录（1.0.9.462 → 1.0.10.499）

> 设备：小米智能存储 RP05（自有设备）· 2026-12-20 实测
>
> 范围：OTA 升级前后的检查清单、升级后恢复 2222 / root 的完整步骤、踩坑记录，以及对比第三方 root 工具脚本的评审与改进建议。
>
> 说明：文中 `<nas-ip>`、`<uid>` 为占位符；不包含真实 IP、UID、序列号、密钥或令牌。root 工具本身不在本仓库内（见 §6.4）。

## 1. 结论摘要

- **升级前**：两份备份（含 `SHA256SUMS`）校验通过；已装第三方插件（百度网盘，`install/enable=true`、`status=running`）；root 工具链路只读预检全通。
- **升级后**：`22 / 2222 / 8443` 全部关闭，`80 / 443 / 5000` 正常。**不是配置丢失**——OTA 把用户自定义的 systemd unit 全部 `stop` 了（unit 文件、`enabled` 软链、`/etc`、`/data` 都原样保留）。
- **恢复**：root 工具（加 `--shell-port 2324`）约半分钟拿回 root → 经 root shell 执行 `systemctl start dropbear-remote.service` → 2222 恢复 → 拉起其余 15 个自定义 unit → 逐项复核。官方插件目录全程只改名、还原后逐项 sha256 一致。
- **踩坑**：工具默认的 2323 root shell 会与本机已有的 `minas-root-shell`（同样 2323）冲突并**误报失败**；加 `--shell-port 2324` 规避（§2.4、§4 步骤 1、§6.2 第 1 条）。
- **评审**：原工具 8 处可改进（2 处 P1：端口占用误判、socat 暴露面）；工具之外的"升级编排"由本仓库 `ops/` 两个脚本补齐（§7）。

## 2. 升级前检查清单

### 2.1 备份（必须）

本机升级前已有两份（NAS 侧 `<pool>/<uid>/data/.nas-config-backups/`，本地另存一份）：

| 备份 | 内容 |
| --- | --- |
| `20261218-pre-ota` | `/etc` overlay 全量（`etc-overlay-upper-full.tar.gz`）、`nas-configs-core.tar.gz`、`nas-configs-sensitive.tar.gz`、Docker 清单 |
| `20261220-supplement` | `/data/bin` 全量、`/data/home/upper` 全量、`/data/minas-root-autostart` + `/data/plugin/*.list` + ACME/caddy/tailscale 归档等杂项、devicekeeper 历史库的**一致性快照**（`sqlite3.backup()` 生成，`PRAGMA quick_check` = ok） |

核对方式：两侧 `sha256sum -c SHA256SUMS`、`gzip -t`、`tar -tzf` 关键条目、SQLite `quick_check`。升级前再在 NAS 上自动复跑一遍（`ops/minas-upgrade-check.sh`，§7）。

### 2.2 第三方插件（root 工具的借用前提）

root 工具通过第三方插件的网页入口执行 `pluginsrc/<插件>/ui/<插件>.cgi`，所以 NAS 上至少要有一个带 `ui/*.cgi` 的第三方插件：

```text
/data/plugin/u<uid>.list        →  "baidupan": install=true, enable=true, status=running
进程                            →  nasbpan 在运行
/nas/pool0/u<uid>/plugin/pluginsrc/baidupan/ui/baidupan.cgi   →  存在（219,512 B）
```

本次 `pluginsrc/` 下只有 `baidupan` 一个条目，工具自动选中它；升级后该插件与入口也原样保留。

### 2.3 root 工具与本机前置

| 检查项 | 本次结果 |
| --- | --- |
| 桌面端证书目录 | `%LOCALAPPDATA%\minasCert`（自动找到：`*_cert.pem` + `*_private_key.pem` + `ca_chain.pem`） |
| Python | 3.13（要求 3.9+，纯标准库） |
| SSH 密钥 | `~/.ssh/id_ed25519_minas` + `.pub` |
| 只读探测 mTLS（443） | OK，uid `<uid>`，SNI `nas.<uid>.<hash>.0` |
| `plugincenter/get_access_token` | code 0，返回 token |
| `filemgr/get_pool_info` → WebDAV 凭据 | OK |
| `PROPFIND /pool0/plugin/pluginsrc/` | 207，条目只有 `baidupan` |
| `GET …/baidupan/ui/baidupan.cgi` | 200，219,512 B |

以上只用桌面端证书做了**只读**试探（取令牌/凭据、列目录、GET 文件），不写 NAS 任何内容；这就是"升级前确认工具可用"的方式。

### 2.4 端口冲突预判（重要）

本机已有 `minas-root-shell.service`：`socat TCP4-LISTEN:2323,bind=127.0.0.1`。而 root 工具默认也用 **2323**，且它的防重复启动判断是 `pgrep -f "TCP-LISTEN:2323"`——会命中已有的 socat，跳过启动自己的，随后验证连 `<nas-ip>:2323`（只绑了 127.0.0.1）失败而误报。

**规避**：跑工具时加 `--shell-port 2324`（或先停 `minas-root-shell`）。

## 3. 升级后的实际状态

升级方式为 App 内 OTA，重启后核对：

| 项 | 升级前 | 升级后 |
| --- | --- | --- |
| 固件 | `1.0.9.462.F24C26D24-REL`（2026-09-28，`dananshan-ota8-rc`） | `1.0.10.499.F24C26D24-REL`（2026-11-12，`dananshan-ota9-rc`，commit `d7ad9b29…`） |
| 端口 | 22、2222、8443、5000、443… | **80 / 443 / 5000 open；22 / 2222 / 8443 refused** |
| 自定义 unit 文件 + 软链 | 16 个 enabled | 原样保留（仍 enabled），但**全部 inactive** |
| `/etc/dropbear/authorized_keys`、`/home/rootx/.ssh/authorized_keys` | 3 + 1 行 | 3 + 1 行不变（OTA 没有重置 `/etc`） |
| `/data/bin`、`/data/plugin`、`/nas/pool0` | — | 原样 |
| `systemctl --failed` | ecryptfs + weston×2 | 仍只有这三项（原厂自带） |

结论：**OTA 只是把所有非官方服务停掉了**（enabled 还在），系统的 root 登录面（dropbear.socket 22）也随之关闭，所以 2222 / root 需要按下面流程恢复。

## 4. 恢复步骤

### 步骤 1：运行 root 工具（`--shell-port 2324`）

```text
python -X utf8 xiaomi-nas-root.py <nas-ip> --shell-port 2324
```

9 步输出（本次实跑）：

| 步 | 动作 | 结果 |
| --- | --- | --- |
| 01 | 定位客户端证书 | OK：`%LOCALAPPDATA%\minasCert`，uid `<uid>`，server `nas.<uid>.<hash>.0` |
| 02 | 取 WebDAV 凭据 + 插件入口令牌 | OK（不显示） |
| 03 | 检查插件源码目录 | OK：借用 `baidupan`（`pluginsrc/` 下共 1 个条目） |
| 04 | 上传 payload / cgi，经 `filemgr/decompress` 得到 0755 的 cgi | OK |
| 05 | 改名 `pluginsrc`、原位换入 cgi | OK |
| 06 | `plugin.cgi` → 以 NAS 用户运行 cgi → `su` → root payload | OK：`ok uid=0 home=/home/rootx` |
| 07 | 还原 `pluginsrc` 并逐项校验 | OK：1 个条目、1 个 cgi 的 sha256 一致 |
| 08 | 清理临时目录 | OK：已删除 `/pool0/data/minas-root-tool` |
| 09 | 验证 root 通道 | OK：root shell **2324** OPEN，已确认 root 提示符 |

本次 payload 顺带做了：确认/追加公钥（两处，`grep` 去重后行数不变）、`systemctl start dropbear.socket`（22 端口）、`socat TCP-LISTEN:2324`。

### 步骤 2：经 root shell 恢复 2222

2324 后面是一个 `bash -li` 的 PTY（任何 TCP 客户端都能发命令），在 root shell 里：

```sh
systemctl start dropbear-remote.service
netstat -ltnp | grep ':2222 '      # 应看到 dropbear 监听 0.0.0.0:2222 / :::2222
```

然后从本机验证：

```text
ssh -i ~/.ssh/id_ed25519_minas -p 2222 root@<nas-ip> 'hostname; grep version /etc/minas.version'
```

> 若这台 NAS 上 2222 本来就不可用（没有 dropbear-remote），可直接用工具留下的 22 端口 SSH：公钥已注入，但该固件的 dropbear 有 exec bug——认证能过、远程命令无输出，交互登录可用。

### 步骤 3：关闭工具的临时 socat，拉起其余自定义 unit

root shell 是**明文无认证**的，用完就关：

```sh
kill <2324 socat 的 PID>        # BusyBox 无 pkill，用 ps w | grep TCP-LISTEN:2324 找 PID
```

然后在 2222 的 root SSH 里拉起被 OTA 停掉的 unit（本次 16 个，每行一个 unit 的清单放在 `/data/minas-upgrade-units.txt`，用脚本一次拉起，见 §7）：

| 类型 | unit |
| --- | --- |
| 常驻服务 | `dropbear-remote`、`minas-root-shell`（127.0.0.1:2323）、`caddy-tailscale`（8443）、`tailscaled-userspace`、`stash-mihomo`、`stash-new`（127.0.0.1:19997）、`clouddrive2-nas`（19798）、`manager-nas`（18080） |
| path / timer 触发 | `devicekeeper-keepalive.path`、`devicekeeper-host-probe.timer` |
| 定时器 | `dnspod-ddns.timer`、`duckdns-nas.timer`、`duckdns-cert-renew.timer`、`lzcylab-cert-renew.timer`、`manager-hosts-refresh.timer`、`stash-wildcard-cert-renew.timer` |

> `devicekeeper-keepalive.service` 由 `.path` 触发，清单里放 `.path` 即可，不用单独 start。

### 步骤 4：复核清单

| 项 | 期望 |
| --- | --- |
| SSH 2222 | 可登录，`/etc/minas.version` = 目标版本 |
| 端口 | `2222`、`8443`、`19997`、`19798` 监听；`2323`、`18080`、`9365` 仅 `127.0.0.1`；`2324` 已消失 |
| 容器 | `/data/docker/docker ps`：`devicekeeper`（healthy）、`stash-new-115`、`clouddrive2-nas-115`、manager 的 5 个容器、`miot_central` 均在运行 |
| devicekeeper | `wget -qO- http://127.0.0.1:9365/api/v1/health` → `"ok":true`，`snapshot_age_seconds` < 1 |
| 第三方插件 | `baidupan` 仍 `running`，`pluginsrc/` 仍只有 `baidupan` |
| 定时器 | `systemctl list-timers --all` 能看到 devicekeeper / dnspod / duckdns / lzcylab / manager / stash 各 timer |
| `systemctl --failed` | 只剩原厂自带的 `ecryptfs`、`weston.service`、`weston.socket` |

> `docker` CLI 不在默认 `PATH`，在 `/data/docker/docker`（`dockerd` 同在 `/data/docker`）。

## 5. 经验

1. **升级后先看状态再怀疑配置**：`systemctl is-active` 一批自定义 unit，若全是 inactive 且 `enabled` 还在，就是"被停"而不是"被删"。
2. **root 工具不做重启持久化**：socat 和 22 端口的 `dropbear.socket` 重启/升级后会消失，每次都要重新跑；2222 那套 `dropbear-remote.service` 是持久层（本次升级后仍在 enabled，只是被停掉）。
3. **root 工具运行期间别装卸插件**：还原步骤会把条目/哈希的变化当成不一致报警。
4. **工具给的 root shell 用完即关**：默认监听所有接口、无认证。
5. **升级前把"只读预检"跑一遍**（§2.3），比升级后才发现证书/插件有问题要从容得多。

## 6. 对比原始 root 工具脚本：评审与改进建议

原始工具：[`lvmaple/minas_plugin`](https://github.com/lvmaple/minas_plugin) 的 `xiaomi-nas-root-tool-1.0.10.499/`（`xiaomi-nas-root.py` + `minas_tool_common.py`，纯标准库）。本仓库不包含它的代码，下表只做行为评审。

### 6.1 原脚本做对、应保留的设计

- **只改名、不写入** 官方插件源码目录；还原前先确认 `pluginsrc` 是本工具建的树（层级/名字/数量校验），不确定就停手，不删任何东西。
- **运行前后逐项比对**：一级条目清单 + 每个 `<插件>.cgi` 的 sha256。
- **`try / finally` 必还原**：任何失败或 Ctrl+C 都执行还原与清理；`--restore` 不需要 root 就能自愈；`--cleanup` 单独清暂存。
- **凭据只在内存**：令牌、WebDAV 密码不落盘不回显。
- **payload 幂等**：公钥 grep 去重、`home` 仅在 `/root` 不可写时改、socat 已存在则跳过。
- **0755 的取得方式**：zip 成员 `external_attr = 0o100755 << 16` + `filemgr/decompress`（WebDAV 直传没有 x 位）。

### 6.2 本次真机暴露的问题与改进建议

| # | 优先级 | 现状（行为） | 本次实测影响 | 建议改法 |
| --- | --- | --- | --- | --- |
| 1 | **P1** | payload 用 `pgrep -f "TCP-LISTEN:<port>"` 判断 socat 是否已起；`verify_shell` 直接连 `<ip>:<port>` | 本机 2323 被 `minas-root-shell`（绑 127.0.0.1）占用 → 工具误判"已在监听"跳过启动 → 验证失败报"payload 已执行但 2323 端口未开"（其实 root 已拿到） | 按监听地址检测（读 `/proc/net/tcp`/`ss -ltn` 看 `0.0.0.0` 或 `::` 上是否监听），或 `pgrep -f "socat.*TCP-LISTEN:<port>,"` 并核对 cmdline 里的 bind；验证失败时区分"端口被他人占用"与"socat 缺失"；默认端口自动避让 |
| 2 | **P1** | `socat TCP-LISTEN:<port>,reuseaddr,fork EXEC:"/bin/bash -li"`：绑定所有接口、明文、无认证 | 局域网内任何主机都能拿到 root shell，直至手动清理 | 默认 `bind=127.0.0.1`，用 `ssh -L/-W` 或 nc 走本地转发；需要直连再显式加 `--shell-bind 0.0.0.0`；报告里写明监听范围与关闭命令 |
| 3 | P2 | 没有 dry-run / 预检 | 升级前只能自己写只读探测（§2.3）才能确认工具链可用 | 增加 `--check`：只做证书定位、mTLS、取令牌、WebDAV 凭据、`pluginsrc` 列表与 cgi GET、端口占用检查；不写 NAS，有问题在任何写入前退出 |
| 4 | P2 | 不核对固件版本 | 工具名写死 1.0.10.499；换固件后只能靠用户自己判断 | 成功后读 `/etc/minas.version` 打印实际版本，与内置期望值不一致时给警告；文档列已实测版本 |
| 5 | P2 | `timeout 20 systemctl start dropbear.socket` 后无结果检查 | 22 端口是否起来、是否被别的服务占着，只能事后自己试 | 把 `systemctl is-active dropbear.socket` 结果写进报告 |
| 6 | P3 | 触发后等完成标记 `10s`（HTTP 200）/ `3s`（其他）；`su` 等 60s，都是硬编码 | 慢盘或高负载时可能空等或提前放弃 | 改成可配置参数 / 环境变量 |
| 7 | P3 | 结尾报告只给 `nc <ip> <port>` 和 SSH 22 说明 | 机器上本来就有 2222 的，还得自己补一句 `systemctl start dropbear-remote` | 报告加：关闭方式（`kill` 该 socat）、优先检查本机已有 SSH 端口 |
| 8 | P3 | README 写 Python 3.9+，仓库根 README 写 3.10+ | 文档不一致 | 统一口径 |

### 6.3 工具职责之外、靠流程补齐的

- **升级后自定义 unit 全部被停** → 恢复编排（本次 `ops/minas-post-upgrade.sh`）。
- **升级前备份校验 + 插件前置确认**（本次 `ops/minas-upgrade-check.sh`）。
- **OTA 后重跑工具本身**：本次是 1.0.10.499 的**第二次真机验证**（第一次是工具作者在 11 月底；本次在"已升级 + 已有自定义服务"的机器上再跑一遍，依然全绿）。

### 6.4 为什么没有直接改上游脚本 / 没有把它复制进本仓库

- 上游仓库 `lvmaple/minas_plugin` 的 `LICENSE` 是「minas_plugin 非商业许可 1.0」，**适用范围只列了 4 个插件目录**（sysmon / pcbackup / dockerctl / motrix），root 工具目录没有明确的再分发授权 → 不把它的代码复制进本仓库。
- 上述 P1/P2 建议适合两条路：给上游提 issue / PR；或只在自己本地副本上打补丁（例如把 `pgrep -f "TCP-LISTEN:%d"` 改成检查监听地址、把 `socat TCP-LISTEN:%d,reuseaddr,fork` 改成 `bind=127.0.0.1`）。
- 本仓库只放**自己写的**升级编排脚本（`ops/`）和本文档。

## 7. 本仓库的配套脚本（`ops/`）

纯 POSIX sh，BusyBox ash 兼容；只依赖 NAS 自带的 `systemctl`、`sha256sum`、`df`、`sed`、`awk`、`netstat`。在 NAS 上以 root 经 2222 运行（或复制到 `/tmp` 后 `sh /tmp/…`）。

### `ops/minas-upgrade-check.sh` — 升级前只读检查

```text
sh minas-upgrade-check.sh [-u units-file] [--no-verify]
```

检查 5 项：固件版本、第三方插件网页入口（`pluginsrc/*/ui/*.cgi`）、备份目录与 `sha256sum -c`、unit 清单状态、`/data` 和 `/nas/pool0` 余量。本次实跑输出（节选）：

```text
== 1/5 固件版本 ==
[ OK ] 当前固件: 1.0.10.499.F24C26D24-REL
== 2/5 第三方插件网页入口（root 工具的借用前提）==
[ OK ] 可用插件入口 1 个: baidupan
== 3/5 备份与校验 ==
[ OK ] 备份校验通过: /nas/pool0/u<uid>/data/.nas-config-backups/20261218-pre-ota/
[ OK ] 备份校验通过: /nas/pool0/u<uid>/data/.nas-config-backups/20261220-supplement/
== 4/5 自定义 unit 状态 ==
[ OK ] 清单 /data/minas-upgrade-units.txt: 共 16 个，active 16 个
== 5/5 磁盘余量 ==
[ OK ] /data: 可用 6.4 GiB（已用 30%）
[ OK ] /nas/pool0: 可用 2692.2 GiB（已用 64%）
```

退出码：0 无 FAIL，1 有 FAIL，2 参数/环境错误。只读，不启动/停止任何服务。

### `ops/minas-post-upgrade.sh` — 升级后拉起自定义 unit

```text
sh minas-post-upgrade.sh [-u units-file] [-w seconds]
```

按清单把 inactive 的 unit `systemctl start`，等 `-w` 秒后逐个复核；已 active 的不动，清单里不存在的记失败。幂等；本次实测：全 active 时零操作退出 0；停掉 `dnspod-ddns.timer` 后再跑，自动拉起并复核通过。退出码：0 全 active，1 仍有非 active。

### unit 清单 `/data/minas-upgrade-units.txt`

每行一个 unit，`#` 注释，示例（本机实际清单，按需替换）：

```text
dropbear-remote.service
minas-root-shell.service
caddy-tailscale.service
tailscaled-userspace.service
stash-mihomo.service
stash-new.service
clouddrive2-nas.service
manager-nas.service
devicekeeper-keepalive.path
devicekeeper-host-probe.timer
dnspod-ddns.timer
duckdns-nas.timer
duckdns-cert-renew.timer
lzcylab-cert-renew.timer
manager-hosts-refresh.timer
stash-wildcard-cert-renew.timer
```

## 8. 遗留与后续

- **devicekeeper 镜像仍是 `local/devicekeeper:1.0.0`**，源码已在 v1.0.3（`publish/xiaomi-nas-devicekeeper`）；升级后容器 healthy，但镜像该重建了（另找时间）。
- **OTA 停掉自定义 unit 的机制**未在官方文档中说明（推测 OTA 脚本 `stop` 了非官方 unit）；下次升级后可先 `systemctl list-units --type=service --state=inactive` 核对，再跑 `minas-post-upgrade.sh`。
- 可选优化：把 `minas-root-shell` 的 2323 或 root 工具的默认端口错开，避免每次都要记得加 `--shell-port`。

## 9. 速查卡

```sh
# ---- 升级前（NAS 上，root 经 2222）----
sh minas-upgrade-check.sh                       # 只读五项检查

# ---- 升级后 2222 不通（本机，Windows / Git Bash）----
python -X utf8 xiaomi-nas-root.py <nas-ip> --shell-port 2324

# ---- 经 root shell（2324）----
systemctl start dropbear-remote.service          # 2222 恢复
# 回到 2222 的 SSH 后：
kill <2324 socat PID>                            # 关掉工具临时 root shell
sh minas-post-upgrade.sh                         # 拉起其余自定义 unit
sh minas-upgrade-check.sh                        # 复核

# ---- 工具中断后的还原（本机，无需 root）----
python xiaomi-nas-root.py <nas-ip> --restore
python xiaomi-nas-root.py <nas-ip> --cleanup
```
