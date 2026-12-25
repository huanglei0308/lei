# Signatrust 证书过期预警生产上线指南与缺口清单

> 整理日期：2026-12-25
> 依据：本地完整链路实测（开启 `cert_expirtion_check` 的 control-server + MySQL/Redis + Kafka + Python 消费者 + SMTP 实发邮件）与代码分析。
> 说明：本文档为脱敏通用版本，所有 `<...>` 占位符需替换为目标环境实际值；各环境的真实 Secret 名称和子键名请按 5.3 节方法现场查询，切勿直接套用。

## 1. 结论

**功能本身可用，全链路已在本地验证通过**（含真实投递到外部邮箱的 SMTP 邮件）。
Signatrust 代码里只包含预警的 **Kafka 生产（Producer）端逻辑**，不包含消费者、邮件/Webhook 发送逻辑。要投入生产使用，需补齐以下 6 个部分：

1. **一个 Kafka 服务端**：能被 control-server Pod 通过 PLAINTEXT（无 SASL/SSL 认证）访问。
2. **一个 Kafka Topic**：提前创建并验证生产者可达。
3. **Secret 里的 control-server 配置**：在挂载给 control-server 的 `server.toml` 里加 `kafka_address` 和 `kafka_topic`。
4. **带 `cert_expirtion_check` feature 的 control-server 镜像**：使用 `Dockerfile.control-server` 构建的镜像，而非不带 feature 的通用构建。
5. **独立部署的消费者 + 邮件/Webhook 发送通道**：订阅 Topic，把 JSON 转成运维通知（邮件/企微/钉钉等），并具备去重、优雅退出能力。
6. **对应环境的配置变更权限与重启窗口**：更新对应 Secret 并重启 control-server Pod（`subPath` 挂载不会热更新）。

---

## 2. 上线前必须现场核实的部署信息

不同环境挂载的 Secret 名称、`server.toml` 在 Secret 中的子键（key）名称、`subPath` 名称可能不一致（某些环境甚至不是标准名字），**上线前务必以 Pod 实际挂载为准**。

只读查询方法（只看卷定义，不读取 Secret 内容）：

```bash
kubectl -n <NAMESPACE> get pod -l component=signatrust-control-server -o json | python3 -c '
import sys, json
d = json.load(sys.stdin)
item = d["items"][0]
vols = {v["name"]: (v.get("configMap", {}).get("name") or v.get("secret", {}).get("secretName")) for v in item["spec"].get("volumes", [])}
for c in item["spec"]["containers"]:
    for m in c.get("volumeMounts", []):
        if "server.toml" in m.get("mountPath", ""):
            print("mountPath:", m["mountPath"], "subPath:", m.get("subPath"), "volumeSource:", vols.get(m["name"]))
'
```

确认以下信息后填入上线命令变量：

| 变量 | 含义 | 示例（仅示意格式） |
| --- | --- | --- |
| `<NAMESPACE>` | control-server 所在 namespace | `your-namespace` |
| `<SECRET_NAME>` | 挂载 `server.toml` 的 Secret 名称 | `your-config-secret` |
| `<SUBKEY>` | 上述 Secret 中对应 control-server `server.toml` 的键名（`subPath` 名） | 以查询结果为准 |

**重要提醒：**

- 有的集群 data-server 和 control-server 共用同一个 Secret 的不同子键，务必只修改上一步查到的 control-server 对应子键，不要覆盖其他子键。
- **严禁用 `kubectl create secret generic ... | kubectl apply` 覆盖整个 Secret**：这会清空 Secret 里其他子键（例如其他服务配置、TLS/密钥等）。只能对目标单个 key 做 merge patch（见 5.3 节）。
- `control-server.domain_name` **已经存在，且不要修改它**：该字段被签名后端用于生成 CRL 分发点 URI（`URI:https://<domain_name>/api/v1/keys/<name>/crl`，见 `src/infra/sign_backend/memory/backend.rs` 与 `src/infra/sign_plugin/x509.rs`）。预警消息 JSON 中的 `domain` 字段直接复用它，可作为区分环境的标识。

### RBAC 权限确认

当前 kubeconfig 对应账号需具备以下权限（可用 `kubectl -n <NAMESPACE> auth can-i ...` 自查）：

- `patch secrets`（更新 Secret）
- `delete pods` 或 `patch deployments`（重启 control-server Pod / rollout restart）
- `get pods` / `get configmaps`（辅助核对）

如果账号权限受限（部分生产集群按最小权限只开放 pod get/exec/port-forward），Secret 修改与 Pod 重启需提变更流程由集群管理员执行。

---

## 3. 代码行为与已知限制（不改代码前提下必须了解）

来源：`src/application/datakey.rs` 中 `start_cert_validity_period_check`、`src/presentation/server/control_server.rs` 启动段、`src/infra/database/model/datakey/repository.rs` 中 `get_all_keys`。

1. **启动条件**：只有 `[control-server]` 下同时存在 `domain_name`、`kafka_address`、`kafka_topic` 三项配置才启动。
   - **缺任意一项时完全静默跳过**：不报错、不打警告日志，不启动检查。
2. **检查频率与阈值**：
   - 每 **24 小时**跑一次；**进程启动时立即跑第一次**。
   - 窗口固定为 **30 天**（`now > expire_at - 30 days`），不可通过配置修改。
3. **判断依据是数据库字段**：比较的是数据库 `data_key.expire_at` 列，**不是**实时解析证书 DER 的 `notAfter`。数据库 `expire_at` 与证书实际有效期可能因历史操作存在偏差，对 30 天预警窗口通常无影响，但排查时以 DB 字段为准。
4. **不按 key 状态过滤**（实测已证实）：
   - `enabled`、`disabled` 等状态都会参与扫描（本地测试中 `key_state=disabled` 的临期 key 实际被推送到了 Kafka）。
   - 不区分 key 类型（PGP / X509 CA / ICA / EE 混在一起），私钥名称可能带 `邮箱:` 前缀（如 `user@example.com:key-name`）。
   - 已过期的 key（`expire_at` 早于当前时间）同样会被推送。
5. **消息投递与失败语义**：
   - 只有扫描结果非空才发消息；没有临期 key 时**不发任何消息**。
   - producer 只配置了 `bootstrap.servers` 和 `acks="all"`，**不支持 SASL/SSL/TLS 认证配置**。
   - 每次发送超时时间为 **10 秒**。如果发送时 Kafka 不可达，日志打 `delivery failed: ...`（error 级别），**本次预警直接丢失，不会补偿重试**，要等到下一次 24 小时 tick 或下次重启 control-server。
   - 每命中一条 key 打一行日志 `cert <name> will exipred at <time>`（注意原代码里 `exipred` 为拼写错误，检索日志时用 `certificate period` 或 `will exipred` 关键字）。成功发送打 `delivered: partition=..., offset=...`。
6. **配置不热更新**：`server.toml` 的文件监听（`watch`）在代码中被注释掉了，且检查任务只在启动时创建。改 Secret 后必须**重启 control-server Pod**。
   - `subPath` 挂载的文件也不会随 Secret 更新自动刷新，同样要求重启 Pod。
7. **多副本重复推送风险**：每个 control-server 副本各自起一个后台检查协程，无 leader 选举。若 control-server 运行 2+ 副本，同一批 key 会收到多份 Kafka 消息，需要消费侧去重。
8. **Kafka 消息格式**（实测原始输出）：

```json
{
  "domain": "signatrust.example.com",
  "expired_certs": [
    {
      "name": "user@example.com:key-exp-10d",
      "expire_at": "2027-01-04 02:15:18 UTC"
    }
  ]
}
```

---

## 4. 生产上线前需要准备的外部资源

### 4.1 Kafka 服务端

- 优先复用已有的 Kafka 集群；如果没有，可在集群内部署一个独立的 Kafka（测试用单节点 KRaft 即可，生产建议多 broker 并配置持久卷）。
- **认证与协议限制**：因为 producer 只支持 PLAINTEXT，目标 Kafka listener 必须允许 PLAINTEXT 连接，且开启 ACL 时不拦截该来源对该 Topic 的 Produce 操作。
  - 如果目标 Kafka **强制 SASL/SSL**，当前代码无法直接连接，必须先改代码扩展 `ClientConfig` 参数（超出“不改代码”范围）。
- **地址可达性（K8s 内常见坑）**：
  - `kafka_address` 应填 control-server Pod 网络可达的 broker 地址（跨 namespace 时用集群内 Service DNS，例如 `kafka.<kafka-ns>.svc.cluster.local:9092`）。
  - Kafka broker 的 `advertised.listeners` **也必须广播该集群内可达的 DNS 名称和端口**。否则 producer 连上 bootstrap 后，从元数据拿到不可达的主机名，`send` 会超时失败。

### 4.2 Topic

- 提前创建专用 Topic（例如 `signatrust-cert-expiry`）。
- 建议配置：
  - `partitions`：1 或 3 均可（当前告警量极小）。
  - `replication.factor`：单机测试 Kafka 用 1，集群 Kafka 建议 3（须不超过 broker 数）。
  - `retention.ms`：建议 >= 7 天（如 `604800000`），避免消费者短暂故障期间消息被过期清理。

### 4.3 control-server 镜像必须带 feature

- feature 名：`cert_expirtion_check`（注意原仓库拼写就是 `expirtion`）。
- 仓库标准镜像构建入口 `make build-control-server-image` 使用的是 `docker/Dockerfile.control-server`，其中构建命令包含 `--features cert_expirtion_check`。
- 不要用 `docker/Dockerfile.data-server` 或 `docker-compose.yaml` 的默认构建产物当作开启预警的 control-server（它们不带该 feature；不带 feature 时函数是空实现，静默返回）。
- **上线后如何确认线上二进制带 feature**：配好三项配置并重启后，日志出现 `start to check certificate period` 即证明 feature 存在；若配置确认无误且没有这行日志，说明镜像没带 feature，需重新构建 control-server 镜像。

### 4.4 消费者服务与通知通道（必须新增）

signatrust 本身不会发邮件。生产需要一个 7x24 常驻的小服务，完成：

- 订阅预警 Topic（独立消费组 ID，消费完成后提交 offset）。
- 解析 JSON，渲染为邮件（SMTP SSL/STARTTLS + 账号密码/授权码）或企微/钉钉机器人 Webhook 请求。
- **优雅退出**：收到 SIGTERM 时调用 `consumer.close()` 干净离开消费组，避免消费组长时间卡在 rebalance（实测中，直接 `kill` 后立刻用原消费组重启会导致短暂卡住）。脚本侧建议配置 `session_timeout_ms`（如 30000）。
- **幂等与去重**：
  - 同一消费组正常情况下不会重发；但重启/重平衡、生产者重试、多 control-server 副本都可能产生重复消息。
  - 消费侧建议按“当天日期 + key 名称 + 到期时间”去重（例如内存 set + 定时清零，或轻量存储），防止收到重复轰炸邮件。
- 邮件投递实测备注：
  - 本地用公共邮箱 SMTP（SSL 465 端口）+ 邮箱地址 + SMTP 授权码已成功实发到外部邮箱。
  - 生产建议用组织邮箱的 SMTP（账号+授权码/密码），凭据放入**消费者专用的独立 Secret** 挂载给消费者 Pod，**不要**放进 signatrust 自身的配置 Secret。
  - 注意邮件发件人域名/SPF；走企业邮箱或主流邮箱 SMTP 服务器代发比裸机直连对方 MX 稳定得多。

### 4.5 变更窗口

- 重启 control-server 主要影响管理界面和控制台 API，**gRPC 数据面签名由 data-server 提供**；仍建议在低峰期操作，避免控制台请求瞬时抖动。
- 上线当天若正好有 30 天内到期的 key，Pod 启动后几秒内就会发出第一条 Kafka 消息。请确保**消费者先于 control-server 就绪**（或消费者首次以 `auto_offset_reset="earliest"` 启动，配合 Topic 保留期接住历史消息）。

---

## 5. 推荐上线步骤

建议先在某测试环境完整跑通一轮，再逐个上生产环境。

### 5.1 部署消费者

参考实现（带 SIGTERM 优雅退出、当日去重、`session_timeout_ms`）：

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
SMTP_STARTTLS = os.environ.get("SMTP_STARTTLS", "0") == "1"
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
    auto_offset_reset="earliest",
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
                smtp_cls = smtplib.SMTP_SSL if SMTP_SSL else smtplib.SMTP
                with smtp_cls(SMTP_HOST, SMTP_PORT, timeout=15) as s:
                    if SMTP_STARTTLS and not SMTP_SSL:
                        s.starttls()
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

- 在目标 namespace 创建**消费者专用** Secret 保存 SMTP 密码/授权码（键名如 `smtp_pass`），通过 Volume 挂载为文件，路径传给 `SMTP_PASS_FILE`。
- 环境变量设置 `KAFKA_BOOTSTRAP`、`KAFKA_TOPIC`、`SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`ALERT_TO`（465 端口设 `SMTP_SSL=1`；587 端口设 `SMTP_SSL=0`、`SMTP_STARTTLS=1`）。
- 设置 `terminationGracePeriodSeconds: 30` 配合脚本里的 SIGTERM 处理。

### 5.2 网络连通性自检

在修改 Secret 前，在目标 namespace 起一个临时网络调试 Pod 验证到 Kafka bootstrap 地址的 TCP 连通：

```bash
kubectl -n <NAMESPACE> run kafka-net-test --rm -it --restart=Never \
  --image=busybox:1.36 -- nc -z -w 3 <KAFKA_HOST> <KAFKA_PORT>
```

如果 Kafka 开了 PLAINTEXT 端口但 `advertised.listeners` 配错，单测 TCP 可能通而发送超时，最终以看到 `delivered:` 日志为准。

### 5.3 安全修改 Secret（只改指定子键，不覆盖整个 Secret）

```bash
# 填入现场查询到的真实值（先 export 或在当前 shell 设置）
export KUBECONFIG=/path/to/your-kubeconfig.yaml   # 若环境变量已设可省略
NS="<NAMESPACE>"
SECRET_NAME="<SECRET_NAME>"          # 第 2 节查到的 Secret 名
SUBKEY="<SUBKEY>"                    # 第 2 节查到的 control-server 配置子键名

WORK=$(mktemp -d)
chmod 700 "$WORK"
cd "$WORK"

# 1) 读出原 control-server 配置到本地临时文件（权限 600，不 cat 打印）
kubectl -n "$NS" get secret "$SECRET_NAME" \
  -o "jsonpath={.data['$SUBKEY']}" | base64 -d > server.toml.orig
chmod 600 server.toml.orig
cp server.toml.orig server.toml.bak

# 2) 仅在 [control-server] 段内新增/替换 kafka_address 和 kafka_topic，不动其他段和 domain_name
python3 - <<'PY'
lines = open("server.toml.orig").read().splitlines(keepends=True)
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

# 生成 merge patch（stringData 只提交这一个 key，K8s 自动编码并保留其他 key）
python3 - "$SUBKEY" <<'PY'
import json, sys
patch = {"stringData": {sys.argv[1]: open("server.toml.new").read()}}
open("patch.json", "w").write(json.dumps(patch))
PY

# 3) 只打印将被修改的 key 名做确认（不要打印 patch.json 内容，里面有 DB 密码等敏感配置）
python3 -c 'import json; print("patch keys:", list(json.load(open("patch.json"))["stringData"].keys()))'

kubectl -n "$NS" patch secret "$SECRET_NAME" --type merge --patch-file patch.json

# 4) 清理本地含敏感信息的临时文件
cd / && rm -rf "$WORK"
```

如果当前账号无权限执行上述 `get/patch secret`，将这一步交由集群管理员执行。

### 5.4 重启 control-server Pod 并验收

`subPath` 挂载不会随 Secret 更新，必须重建 Pod。优先用滚动重启 Deployment：

```bash
# 先查出 control-server 所属 Deployment 名称
kubectl -n "$NS" get deploy
kubectl -n "$NS" rollout restart deployment <CONTROL_SERVER_DEPLOYMENT>
kubectl -n "$NS" rollout status deployment <CONTROL_SERVER_DEPLOYMENT>
```

如果没有 Deployment 权限但有 delete pods 权限，也可直接删旧 Pod 让控制器重建：

```bash
kubectl -n "$NS" delete pod -l component=signatrust-control-server
```

验收标准（按顺序全部满足）：

1. **新日志出现检查启动标志**：

   ```bash
   kubectl -n "$NS" logs -l component=signatrust-control-server --tail=500 \
     | grep -E 'certificate period|will exipred|delivered:|delivery failed|cert validity'
   ```
   - 看到 `start to check certificate period` → 证明配置三项齐全 **且** 二进制带 `cert_expirtion_check` feature。
   - 如果什么相关日志都没有 → 检查是否改了正确的 Secret 子键（重新执行第 2 节脚本核对挂载源和 `subPath`）、三项配置是否在 `[control-server]` 段内、Pod 是否确实重建了。
2. **投递结果**：
   - 若库里有 30 天内到期的 key：应看到若干行 `cert ... will exipred at ...` 和一行 `delivered: partition=..., offset=...`。
   - 若库里没有 30 天内到期的 key：只有 `start to check certificate period`，没有 `delivered:` 属于**正常**（无临期不推送）。可手工在 Kafka 里发一条测试 JSON 验证消费者到邮箱的链路。
   - 若出现 `delivery failed` 持续出现 → 检查 `kafka_address`、advertised.listeners、PLAINTEXT 权限。
3. **消费者收到消息并发出邮件**：消费者日志有发送成功记录，指定收件邮箱收到邮件，且 `domain`、证书名称和到期时间正确。

---

## 6. 回滚方法

回滚只影响预警，不影响密钥和签名：

1. 用 5.3 节同样的 merge patch 方式，把对应 Secret 子键恢复为备份的 `server.toml.bak`（即删掉 `kafka_address` 和 `kafka_topic` 两行）。
2. 重启 control-server Pod。
3. 观察启动日志不再出现 `start to check certificate period` 即可。
4. 消费者 Deployment 可一并缩容到 0 或删除。

---

## 7. 上线检查清单（Checklist）

- [ ] 已用第 2 节脚本核实本环境实际的 Secret 名和 control-server `server.toml` 子键（`subPath`）名，未照抄其他环境名字。
- [ ] 目标 Kafka 已部署/接入，确认 **PLAINTEXT** 可访问（当前代码不支持 SASL/SSL）。
- [ ] Kafka `advertised.listeners` 对 control-server 所在 Pod 网段可达。
- [ ] 专用 Topic 已创建，`replication.factor` 合法，`retention.ms` >= 7 天。
- [ ] 消费者服务已部署并就绪，SMTP/授权码凭据存于消费者专用 Secret，测试邮件已收到。
- [ ] 消费者具备优雅退出（`consumer.close()`）和当日去重逻辑。
- [ ] 确认线上 control-server 镜像由 `Dockerfile.control-server`（含 `--features cert_expirtion_check`）构建。
- [ ] 只做了目标子键的 merge patch，未覆盖整个 Secret。
- [ ] 未修改 `control-server.domain_name` 原值（避免影响 CRL 分发点 URI）。
- [ ] 当前账号具备改 Secret / 重启 Pod 权限，或已由管理员协助执行。
- [ ] 已重启 control-server Pod，启动日志出现 `start to check certificate period`。
- [ ] 有临期 key 时 Kafka 投递日志出现 `delivered:`，且目标邮箱收到对应邮件。
- [ ] 变更前后本地临时 `server.toml` / `patch.json` 文件已清理。
