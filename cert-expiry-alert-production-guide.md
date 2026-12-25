# Signatrust 证书过期预警生产上线指南与缺口清单

> 整理日期：2026-12-25
> 依据：本地完整链路实测（宿主机构建开启 `cert_expirtion_check` 的 control-server + 本地 MySQL/Redis + 本地 Kafka + Python 消费者 + Mailpit/QQ 邮箱 SMTP 实发邮件），代码静态分析，以及对生产集群的只读检查。
> 适用代码仓库：`/home/signatrust/signatrust`

## 1. 结论

**功能本身可用，全链路已在本地验证通过**（包括真实投递到 `1918563502@qq.com` 的 QQ 邮箱邮件）。
但目前**各生产环境没有任何证书过期预警在运行**，且代码里只包含**生产（Producer）端逻辑**，不包含消费者、邮件/Webhook 发送逻辑。

要把该功能上生产，需要补齐以下 6 个部分：

1. **一个 Kafka 服务端**：能被 control-server Pod 通过 PLAINTEXT（无 SASL/SSL 认证）访问。
2. **一个 Kafka Topic**：提前创建并验证生产者可达。
3. **Secret 里的 control-server 配置**：在 `signatrust-secrets` 中 control-server 对应的 TOML key 里加 `kafka_address` 和 `kafka_topic`。
4. **带 `cert_expirtion_check` feature 的 control-server 镜像**：确认线上镜像是用 `Dockerfile.control-server` 构建的，而不是不带 feature 的通用构建。
5. **独立部署的消费者 + 邮件/Webhook 发送通道**：订阅 Topic，把 JSON 转成运维通知（邮件/企微/钉钉等），并具备去重、优雅退出能力。
6. **对应环境的配置变更权限与重启窗口**：更新 Secret 并重启 control-server Pod（`subPath` 挂载不会热更新）。

---

## 2. 生产现状盘点（2026-12-25 只读核实）

三个生产环境的 control-server Pod 日志中都没有 `start to check certificate period`，确认到期检查当前**未在运行**。各集群配置挂载及当前 kubeconfig 账号权限如下：

| 环境 | Kubeconfig 文件（`/home/signatrust/kubeconfig/` 下） | Namespace | server.toml 挂载来源（Secret / subPath key） | 当前 SA 对 Secret / 重启 Pod 权限 | control-server 副本数 |
| --- | --- | --- | --- | --- | --- |
| openEuler CN4 生产 | `openeuler-signatrust-cn4-prod-kubeconfig` | `openeuler-signatrust` | Secret `signatrust-secrets` / **`control-server-toml-new`** | 无 `get/patch/update secrets`，无 `delete pods` / `patch deployments`（需管理员执行） | 1 |
| CANN 生产 | `cann-signatrust-prod-kubeconfig` | `cann-signatrust` | Secret `signatrust-secrets` / `control-server-toml` | 有 Secret 读写、`delete pods`、`patch deployments` 权限 | 1 |
| openUBMC 生产 | `openubmc-signatrust-prod-kubeconfig` | `signatrust` | Secret `signatrust-secrets` / `control-server-toml` | 有 Secret 读写、`delete pods`、`patch deployments` 权限 | 1 |
| 香港测试集群（建议先行灰度） | `infra-hk-test-cluster-001-signatrust-kubeconfig` | `signatrust` | Secret `signatrust-secrets` / `control-server-toml` | 有 Secret 读写、`delete pods`、`patch deployments` 权限 | 未核对 |

**重要提醒：**

- CN4 生产的 control-server 挂载的是 Secret 里的 **`control-server-toml-new`** 子键，不是 `control-server-toml`。改错子键不会生效。
- **严禁用 `kubectl create secret generic ... | kubectl apply` 覆盖整个 `signatrust-secrets`**：这会清空 Secret 里其他子键（例如 data-server 配置、TLS/密钥等）。只能对目标单个 key 做 merge patch（见 5.3 节安全命令）。
- `control-server.domain_name` **已经存在，且不要修改它**：该字段被签名后端用于生成 CRL 分发点 URI（`URI:https://<domain_name>/api/v1/keys/<name>/crl`，见 `src/infra/sign_backend/memory/backend.rs` 与 `src/infra/sign_plugin/x509.rs`）。预警消息 JSON 中的 `domain` 字段直接复用它，可作为区分环境的标识。

---

## 3. 代码行为与已知限制（不改代码前提下必须了解）

来源：`src/application/datakey.rs:747-808`、`src/presentation/server/control_server.rs:186-199`、`src/infra/database/model/datakey/repository.rs:284-333`。

1. **启动条件**：只有 `[control-server]` 下同时存在 `domain_name`、`kafka_address`、`kafka_topic` 三项配置才启动。
   - **缺任意一项时完全静默跳过**：不报错、不打警告日志，不启动检查。
2. **检查频率与阈值**：
   - 每 **24 小时**跑一次；**进程启动时立即跑第一次**。
   - 窗口固定为 **30 天**（`now > expire_at - 30 days`），不可通过配置修改。
3. **判断依据是数据库字段**：比较的是数据库 `data_key.expire_at` 列，**不是**实时解析证书 DER 的 `notAfter`。
   - 历史上存在过 DB `expire_at` 与证书 notAfter 有偏差（漂移）的情况（参考 `default-x509ee` 续期 SOP），少量分钟级偏差对 30 天预警窗口无实际影响。
4. **不按 key 状态过滤**（本地实测已证实）：
   - `enabled`、`disabled`、`deleted` 等所有状态都会参与扫描；`key_state=disabled` 且 5 天后到期的测试 key 实际被推送到了 Kafka。
   - 也不区分 key 类型（PGP / X509 CA / ICA / EE 混在一起），私钥名称带 `邮箱:` 前缀（如 `admin@example.com:key-exp-10d`）。
   - 已过期的 key（`expire_at` 早于当前时间）同样会被推送。
5. **消息投递与失败语义**：
   - 只有扫描结果非空才发消息；没有临期 key 时**不发任何消息**。
   - producer 只配置了 `bootstrap.servers` 和 `acks="all"`，**不支持 SASL/SSL/TLS 认证配置**。
   - 每次发送超时时间为 **10 秒**。如果发送时 Kafka 不可达，日志打 `delivery failed: ...`（error 级别），**本次预警直接丢失，不会补偿重试**，要等到下一次 24 小时 tick 或下次重启 control-server。
   - 每命中一条 key 打一行日志 `cert <name> will exipred at <time>`（原代码里 exipred 为拼写错误，检索日志时注意）。成功发送打 `delivered: partition=..., offset=...`。
6. **配置不热更新**：`server.toml` 的 `watch` 在代码中被注释掉了，且检查任务只在启动时创建。改 Secret 后必须**重启 control-server Pod**。
   - `subPath` 挂载的文件也不会随 Secret 更新自动刷新，同样要求重启 Pod。
7. **多副本重复推送风险**：每个 control-server 副本各自起一个后台检查协程，无 leader 选举。当前三个生产集群均为 1 副本，暂无此问题；若将来扩容到 2+ 副本，同一批 key 会收到多份 Kafka 消息，需要消费侧去重。
8. **Kafka 消息格式**（本地实测原始输出）：

```json
{
  "domain": "openeuler.example.cn",
  "expired_certs": [
    {
      "name": "admin@example.com:key-exp-10d",
      "expire_at": "2027-01-04 02:15:18 UTC"
    }
  ]
}
```

---

## 4. 生产上线前需要准备的外部资源

### 4.1 Kafka 服务端

- 优先复用组织内已有的 Kafka 集群；如果没有，可在集群内部署一个独立的 Kafka（测试用单节点 KRaft 即可，生产建议 3 broker 并配置持久卷）。
- **认证与协议限制**：因为 producer 只支持 PLAINTEXT，目标 Kafka listener 必须允许 PLAINTEXT 连接，且开启 ACL 时不拦截匿名用户对该 Topic 的 Produce 操作。
  - 如果目标 Kafka **强制 SASL/SSL**，当前代码无法直接连接，必须先改代码扩展 `ClientConfig` 参数（超出本次“不改代码”范围）。
- **地址可达性（K8s 内常见坑）**：
  - `kafka_address` 应填 control-server Pod 网络可达的 broker 地址（跨 namespace 时用集群内 Service DNS，例如 `kafka.kafka.svc.cluster.local:9092`）。
  - Kafka broker 的 `advertised.listeners` **也必须广播该集群内可达的 DNS 名称和端口**。否则 producer 连上 bootstrap 后，从元数据拿到不可达的 Pod IP/主机名，`send` 会超时失败。

### 4.2 Topic

- 提前创建专用 Topic（例如 `signatrust-cert-expiry`）。
- 建议配置：
  - `partitions`：1 或 3 均可（当前告警量极小）。
  - `replication.factor`：单机测试 Kafka 用 1，集群 Kafka 建议 3（须不超过 broker 数）。
  - `retention.ms`：建议 >= 7 天（如 `604800000`），避免消费者短暂故障期间消息被过期清理。

### 4.3 control-server 镜像必须带 feature

- feature 名：`cert_expirtion_check`（注意原仓库拼写就是 `expirtion`）。
- 仓库标准生产镜像构建入口 `make build-control-server-image`（`Makefile` 第 52-53 行）使用的是 `docker/Dockerfile.control-server`，其中构建命令包含 `--features cert_expirtion_check`。
- 不要用 `docker/Dockerfile.data-server` 或 `docker-compose.yaml` 的默认构建产物当作开启预警的 control-server（它们不带该 feature；不带 feature 时函数是空实现，静默返回）。
- **上线后如何确认线上二进制带 feature**：配好三项配置并重启后，日志出现 `start to check certificate period` 即证明 feature 存在；若配置确认无误且没有这行日志，说明镜像没带 feature，需重新构建 control-server 镜像。

### 4.4 消费者服务与通知通道（必须新增）

signatrust 本身不会发邮件。生产需要一个 7x24 常驻的小服务，完成：

- 订阅预警 Topic（独立消费组 ID，消费完成后提交 offset）。
- 解析 JSON，渲染为邮件（SMTP SSL/STARTTLS + 账号密码/授权码）或企微/钉钉机器人 Webhook 请求。
- **优雅退出**：收到 SIGTERM 时调用 `consumer.close()` 干净离开消费组，避免消费组长时间卡在 rebalance（本地实测中，直接 `kill` 复用原消费组会导致短暂卡住）。脚本侧可增加 `session_timeout_ms` 配置（如 30000）加速异常接管。
- **幂等与去重**：
  - 同一消费组正常情况下不会重发；但重启/重平衡、生产者重试、多 control-server 副本都可能产生重复消息。
  - 消费侧建议按“当天日期 + key 名称”去重（例如本地落一个小 sqlite / 内存缓存当日内已通知列表，或记录已处理的最大 offset/消息指纹），防止运维人员收到重复轰炸邮件。
- 邮件投递实测备注：
  - 本地用 `smtp.qq.com:465`（SSL）+ 邮箱地址 + 16 位 SMTP 授权码已成功实发到 QQ 邮箱。
  - 生产建议用组织邮箱的 SMTP（账号+授权码/密码），凭据放入独立 K8s Secret 挂载给**消费者** Pod，**不要**放进 signatrust 的 `signatrust-secrets`。
  - 注意邮件发件人域名/SPF，若用自建 SMTP 直接投递公网邮箱容易进垃圾箱；走企业邮箱或 QQ/163 SMTP 服务器代发稳定。

### 4.5 变更权限与窗口

- 重启 control-server 只影响管理界面、控制台 API 和后台 CRL/检查任务，**不影响 gRPC 数据面签名**（签名由 data-server 提供）。重启期间控制台可能有几秒连接抖动。
- 上线当天若正好有 30 天内到期的 key，Pod 启动后几秒内就会发出第一条 Kafka 消息。请确保**消费者先于 control-server 就绪**，避免启动首条消息发出时没人消费（即便没人消费，Topic 保留期内后续消费者上线仍能从 `earliest` 消费到，取决于 `auto_offset_reset` 设置）。

---

## 5. 推荐上线步骤

建议顺序：**先在香港测试集群（`infra-hk-test-cluster-001`）跑通 1 天 → 再上 CANN / openUBMC / CN4 生产**。

### 5.1 部署消费者

以下是参考实现（在本地测试脚本基础上加入了 SIGTERM 优雅退出和 `session_timeout_ms`）：

保存为 `expiry_consumer.py`（依赖 `pip install kafka-python`，SMTP 凭据通过环境变量/文件读取）：

```python
import html, json, os, signal, smtplib, sys, time
from email.message import EmailMessage
from email.utils import formatdate
from kafka import KafkaConsumer

BOOTSTRAP = os.environ["KAFKA_BOOTSTRAP"]          # 例: kafka.kafka.svc.cluster.local:9092
TOPIC = os.environ.get("KAFKA_TOPIC", "signatrust-cert-expiry")
GROUP = os.environ.get("KAFKA_GROUP", "signatrust-cert-expiry-mailer")
SMTP_HOST = os.environ["SMTP_HOST"]
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_SSL = os.environ.get("SMTP_SSL", "1") == "1"
SMTP_USER = os.environ["SMTP_USER"]
SMTP_PASS = open(os.environ["SMTP_PASS_FILE"]).read().strip()
ALERT_TO = [x.strip() for x in os.environ["ALERT_TO"].split(",") if x.strip()]
ALERT_FROM = os.environ.get("ALERT_FROM", SMTP_USER)

running = True
def stop(*_):
    global running
    running = False
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

consumer = KafkaConsumer(
    TOPIC,
    bootstrap_servers=[BOOTSTRAP],
    group_id=GROUP,
    auto_offset_reset="earliest",   # 首次上线能接住 control-server 启动时发出的第一条消息
    enable_auto_commit=True,
    session_timeout_ms=30000,
)

seen_today = set()
try:
    while running:
        records = consumer.poll(timeout_ms=1000)
        for tp, msgs in records.items():
            for record in msgs:
                payload = json.loads(record.value.decode("utf-8"))
                certs = payload.get("expired_certs", [])
                # 当日去重，避免重复投递/多副本重复告警
                fresh = [c for c in certs if (c.get("name"), c.get("expire_at")) not in seen_today]
                for c in certs:
                    seen_today.add((c.get("name"), c.get("expire_at")))
                if not fresh:
                    continue
                domain = payload.get("domain", "unknown")
                lines = "\n".join(f"- {c['name']}  (expire_at: {c['expire_at']})" for c in fresh)
                msg = EmailMessage()
                msg["Subject"] = f"[Signatrust 证书到期预警] {domain} ({len(fresh)} 个)"
                msg["From"] = ALERT_FROM
                msg["To"] = ", ".join(ALERT_TO)
                msg["Date"] = formatdate(localtime=True)
                msg.set_content(f"站点 {domain} 以下证书在 30 天内到期或已过期：\n\n{lines}\n")
                with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as s:
                    s.login(SMTP_USER, SMTP_PASS)
                    s.send_message(msg)
                print(f"sent alert for {len(fresh)} certs from {domain}", flush=True)
finally:
    consumer.close()
```

容器化参考：

```dockerfile
FROM python:3.12-slim
RUN pip install --no-cache-dir kafka-python
COPY expiry_consumer.py /app/expiry_consumer.py
ENTRYPOINT ["python3", "-u", "/app/expiry_consumer.py"]
```

K8s Deployment 要点：

- 在目标 namespace 创建专用 Secret（如 `signatrust-mailer-secret`）保存 SMTP 密码/授权码（键名如 `smtp_pass`），通过 Volume 挂载为文件，路径传给 `SMTP_PASS_FILE`。
- 环境变量设置 `KAFKA_BOOTSTRAP`、`KAFKA_TOPIC`、`SMTP_HOST`、`SMTP_PORT`（465 配合 `SMTP_SSL=1`；若用 587 则将代码中的 `SMTP_SSL` 改为 `0` 并加 `s.starttls()`）、`SMTP_USER`、`ALERT_TO`。
- 设置 `terminationGracePeriodSeconds: 30` 配合脚本里的 SIGTERM 处理。

### 5.2 网络连通性自检

在修改 Secret 前，在目标 namespace 起一个临时网络调试 Pod（或在有权限的环境 exec 进 control-server Pod）验证到 Kafka bootstrap 地址的 TCP 连通：

```bash
kubectl -n <NAMESPACE> run kafka-net-test --rm -it --restart=Never \
  --image=busybox:1.36 -- nc -z -w 3 <KAFKA_HOST> <KAFKA_PORT>
```

如果 Kafka 开了 PLAINTEXT 端口但 `advertised.listeners` 配错，单测 TCP 可能通而发送超时，最终以 5.4 节看到 `delivered:` 日志为准。

### 5.3 安全修改 Secret（只改指定子键，不覆盖整个 Secret）

```bash
# 以 CANN 为例；CN4 需换 kubeconfig、NS=openeuler-signatrust，且 SUBKEY=control-server-toml-new
KC=/home/signatrust/kubeconfig/cann-signatrust-prod-kubeconfig
NS=cann-signatrust
SUBKEY=control-server-toml          # CN4 改为 control-server-toml-new
WORK=$(mktemp -d)
chmod 700 "$WORK"
cd "$WORK"

# 1) 读出原 control-server 配置到本地临时文件（权限 600，不 cat 打印）
kubectl --kubeconfig="$KC" -n "$NS" get secret signatrust-secrets \
  -o "jsonpath={.data['$SUBKEY']}" | base64 -d > server.toml.orig
chmod 600 server.toml.orig

# 2) 备份并生成新配置：仅在 [control-server] 段内新增/替换 kafka_address 和 kafka_topic，不动其他段
cp server.toml.orig server.toml.bak
python3 - "$SUBKEY" <<'PY'
import sys

path = "server.toml.orig"
lines = open(path).read().splitlines(keepends=True)
start = next(i for i, l in enumerate(lines) if l.strip() == "[control-server]")
end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))

section = lines[start:end]
adds = {
    "kafka_address": 'kafka_address = "kafka.kafka.svc.cluster.local:9092"',  # 改成实际 Kafka 地址
    "kafka_topic":   'kafka_topic = "signatrust-cert-expiry"',
}
new_section = []
seen = set()
for line in section:
    key = line.split("=", 1)[0].strip()
    if key in adds:
        new_section.append(adds[key] + "\n")
        seen.add(key)
    else:
        new_section.append(line)
for k, v in adds.items():
    if k not in seen:
        new_section.append(v + "\n")

open("server.toml.new", "w").writelines(lines[:start] + new_section + lines[end:])
PY

# 生成 merge patch（用 stringData 只提交这一个 key，K8s 会自动编码并保留其他 key）
python3 - "$SUBKEY" <<'PY'
import json, sys
patch = {"stringData": {sys.argv[1]: open("server.toml.new").read()}}
open("patch.json", "w").write(json.dumps(patch))
PY

# 3) 确认 patch 文件只包含目标子键后执行（内容不要 echo 到终端/群聊）
python3 -c 'import json; print("patch keys:", list(json.load(open("patch.json"))["stringData"].keys()))'

kubectl --kubeconfig="$KC" -n "$NS" patch secret signatrust-secrets \
  --type merge --patch-file patch.json

# 4) 清理本地含敏感信息的临时文件
cd / && rm -rf "$WORK"
```

**CN4 特别注意**：当前 kubeconfig（`lianghaoxing-developer-sa`）没有 patch Secret / 重启 Pod 权限。CN4 的这一步及下一步需提变更工单由集群管理员执行，或由有权限的账号操作。

### 5.4 重启 control-server Pod 并验收

`subPath` 挂载不会随 Secret 更新，必须重建 Pod。优先用滚动重启 Deployment（保持服务不中断）：

```bash
# 先查出 control-server 所属 Deployment 名称
kubectl --kubeconfig="$KC" -n "$NS" get pod -l component=signatrust-control-server \
  -o jsonpath='{.items[*].metadata.labels}' # 或直接 kubectl get deploy 查看
kubectl --kubeconfig="$KC" -n "$NS" rollout restart deployment <CONTROL_SERVER_DEPLOYMENT>
kubectl --kubeconfig="$KC" -n "$NS" rollout status deployment <CONTROL_SERVER_DEPLOYMENT>
```

如果没有 Deployment 权限但有 delete pods 权限，也可直接删旧 Pod 让 Deployment 控制器重建：

```bash
kubectl --kubeconfig="$KC" -n "$NS" delete pod -l component=signatrust-control-server
```

验收标准（按顺序全部满足）：

1. **新日志出现检查启动标志**：

   ```bash
   kubectl --kubeconfig="$KC" -n "$NS" logs -l component=signatrust-control-server --tail=500 \
     | grep -E 'certificate period|will exipred|delivered:|delivery failed|cert validity'
   ```
   - 看到 `start to check certificate period` → 证明配置三项齐全 **且** 二进制带 `cert_expirtion_check` feature。
   - 如果什么相关日志都没有 → 检查是否改了正确的 Secret key（CN4 是 `control-server-toml-new`）、三项配置是否在 `[control-server]` 段内、Pod 是否确实重建了。
2. **投递结果**：
   - 若库里有 30 天内到期的 key：应看到若干行 `cert ... will exipred at ...` 和一行 `delivered: partition=..., offset=...`。
   - 若库里没有 30 天内到期的 key：只有 `start to check certificate period`，没有 `delivered:` 属于**正常**（无临期不推送）。可手工在 Kafka 里发一条测试 JSON 验证消费者到邮箱的链路。
   - 若出现 `delivery failed: ...` 或 `delivery failed` 持续出现 → 检查 `kafka_address`、advertised.listeners、PLAINTEXT 权限。
3. **消费者收到消息并发出邮件**：消费者日志有发送成功记录，指定收件邮箱收到邮件，且 `domain`、证书名称和到期时间正确。

---

## 6. 回滚方法

回滚只影响预警，不影响密钥和签名：

1. 把 Secret `signatrust-secrets` 中对应 control-server key 里的 `kafka_address` 和 `kafka_topic` 两行删除（恢复 `server.toml.bak` 方式同理用 merge patch）。
2. 重启 control-server Pod。
3. 观察启动日志不再出现 `start to check certificate period` 即可。
4. 消费者 Deployment 可一并缩容到 0 或删除。

---

## 7. 上线检查清单（Checklist）

- [ ] 目标 Kafka 已部署/接入，确认 **PLAINTEXT** 可访问（当前代码不支持 SASL/SSL）。
- [ ] Kafka `advertised.listeners` 对 control-server 所在 Pod 网段可达。
- [ ] 专用 Topic 已创建，`replication.factor` 合法，`retention.ms` >= 7 天。
- [ ] 消费者服务已部署并就绪，SMTP/授权码凭据存于独立 Secret，测试邮件已收到。
- [ ] 消费者具备优雅退出（`consumer.close()`）和当日去重逻辑。
- [ ] 确认线上 control-server 镜像由 `Dockerfile.control-server`（含 `--features cert_expirtion_check`）构建。
- [ ] 修改的是正确的 Secret 子键（CANN/openUBMC：`control-server-toml`；CN4：`control-server-toml-new`），且只做 merge patch，未覆盖整个 Secret。
- [ ] 未修改 `control-server.domain_name` 原值（避免影响 CRL 分发点 URI）。
- [ ] 已重启 control-server Pod，启动日志出现 `start to check certificate period`。
- [ ] 有临期 key 时 Kafka 投递日志出现 `delivered:`，且目标邮箱收到对应邮件。
- [ ] CN4 变更由有权限的管理员执行，变更前后本地临时 `server.toml` / `patch.json` 文件已清理。

## 8. 附：本地验证环境现状（2026-12-25）

本地验证环境在本机仍在运行，方便参考和复测：

- 本地二进制（含 feature）：`/home/signatrust/signatrust/target/release/{control-server,data-server,control-admin}`
- 本地运行中的容器：`signatrust-mysql`（3306）、`signatrust-redis`（6379）、`signatrust-kafka`（9092，topic `cert-expiration-test`）、`signatrust-mailpit`（SMTP 1025、网页 8025）
- 后台消费者：脚本在 `/tmp/signatrust-exp-test/expiry_consumer.py`（当前配置为往 `1918563502@qq.com` 发真实邮件；`smtp.qq.com` 授权码文件在 `/tmp/signatrust-exp-test/qq_smtp_pass`）。不需要继续往 QQ 发信时先执行 `kill $(cat /tmp/signatrust-exp-test/consumer.pid)`。
