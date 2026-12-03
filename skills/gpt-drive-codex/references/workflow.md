# 操作协议（Python 3.9+，标准库及 Git 命令）

## 在研发 Agent 中加载

研发方指负责接收产品任务、在 canonical 项目开发验证、发回研发交接的 Agent。同一项目可在不同宿主间切换，继续使用同一份 schema 1 配置、project ID、基线和两个长期 Handoff。切换前结束上一 Agent 的写入，继续遵守同期单写者约定。

将发布包中的整个 `gpt-drive-codex/` 安装到宿主支持的 Skill 目录，保留 `SKILL.md`、`references/` 和 `scripts/`。可以对解包后的 `scripts/install.py` 使用 `install --skills-dir <目标父目录>`，它会拒绝覆盖手动修改的安装。按需在宿主的项目规则中加入一句“研发交接和项目镜像同步时使用 gpt-drive-codex”，例如 Claude Code 的 `CLAUDE.md`。现有规则文本由项目维护者管理。

| 研发 Agent 宿主 | 项目级 Skill 目录 | 显式调用 |
| --- | --- | --- |
| Codex | `.agents/skills/gpt-drive-codex/` | `$gpt-drive-codex` |
| Claude Code | `.claude/skills/gpt-drive-codex/` | `/gpt-drive-codex` |
| Google Antigravity | `.agents/skills/gpt-drive-codex/` | `/gpt-drive-codex` |
| DeepSeek Harness（DSH） | 项目 `.dsh/skills/gpt-drive-codex/`；用户 `~/.dsh/skills/gpt-drive-codex/`；也接受 `.agents/skills/` | `skill({ name: "gpt-drive-codex" })`，或明确要求使用该 Skill |
| 接入其他模型的开发 Agent | 使用其宿主的 Agent Skills 目录或加载机制 | 使用宿主的调用方式，或明确要求读取已加载 Skill 的 `SKILL.md` |

目录与调用方式参考各宿主文档。 [Codex Skills](https://learn.chatgpt.com/docs/build-skills) · [Claude Code Skills](https://code.claude.com/docs/en/skills) · [Google Antigravity Skills](https://antigravity.google/docs/skills) · [DeepSeek Harness Skills](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.zh.md)

DeepSeek Harness 本地 Skill provider 接受目录包 `<name>/SKILL.md`，项目根优先扫描 `.dsh/skills/`，其次 `.agents/skills/`；用户级也支持 DSH home 的 `skills/` 与 `~/.agents/skills/`。项目根是最近含 `.git` 的祖先，缺少 Git 时使用当前工作目录。安装完整 `gpt-drive-codex/` 文件夹，不递归发现子目录中的额外 `SKILL.md`。DSH 的综合说明见 [deepseek-harness.md](deepseek-harness.md)。

完整同步需要宿主能运行 Python 3.9+、Git 命令，并拥有 canonical 项目与 Google Drive Desktop 镜像对应路径的操作权限。先用 `doctor` 检查绑定，再按当轮授权操作。云端宿主若只能访问代码工作区，可以开发、验证和准备交接摘要与 Changed Files，再交由有权限的本地研发 Agent 执行 Desktop 同步。DSH 是开发 Agent 宿主；模型的供应商、Skill 加载、文件访问和命令执行权限彼此独立。

## 安装与初始化

`<skill>` 是安装后的 Skill 根目录。用户级安装一份即可支持多项目；默认不动 `~/.codex/AGENTS.md`、config.toml 或其他全局规则。

```sh
python3 skills/gpt-drive-codex/scripts/install.py install --skills-dir "$HOME/.agents/skills"
```

也可把完整文件夹放入某项目 `.agents/skills/`，但会产生项目副本维护成本；不要同时安装多个同名副本。安装脚本拒绝覆盖未登记或已修改的目录；升级保留可恢复备份。官方文档支持 `.agents/skills` 用户/项目发现；自动触发是模型选择，不是硬保证。新会话显式 `$gpt-drive-codex` 是诊断入口。

初始化前：定位真实 Git root（如非 Git 项目则明确 canonical root），读取已有 AGENTS / override 及适用规则；只列 Google Drive Desktop 顶层目录以定位挂载，不递归扫描其内容。让用户确认唯一项目镜像路径；不能仅凭同名目录就选择。无 Desktop 客户端或挂载不可访问时报告缺条件；脚本不安装客户端、不建立账号授权。

运行 `init` 需要 canonical 和 mirror 两个已存在、互不嵌套的目录。镜像可以是用户选定 Desktop 目录中新建的空项目子目录。根路径必须为实际绝对路径（macOS `/tmp`、`/var` 是别名，先 resolve 后传入）。已有项目 init 只追加入口，不重写已有 Handoff；两个 root 写相同随机 project ID。配置含机器路径，保存在 `.gpt-drive-codex/`，不得共享或提交。初始化在创建私有状态前检查排除：有 Git 用 ls-files 和实际 check-ignore 检查目录/子路径；缺少保护默认停。Agent 获得项目初始化授权时可使用 `init --protect-private`，仅在必要时在根 .gitignore 末尾追加 `/.gpt-drive-codex/`，保留已有内容和 Git 配置；不 untrack 已进入 index 的文件。无 Git 时只接受末尾有效排除声明，明确标 ROOT_RULE_PRESENT_NO_GIT，未来 git init 后须 doctor 再检。已有 .gitignore 变更前内容在首次 init 的本地 backup 保留。项目标识 `.gpt-drive-codex-project.json` 可以共享，不含机器路径。

有 `AGENTS.override.md` 的项目脚本拒绝自动入口注入；Human / Agent 在已授权项目范围内审查实际生效入口，手工加入同一短指令后再进行配置适配。第一版不自动绕过 override，不支持从此失败状态强行 init。选择移除空闲 override 或保留手工适配，由项目负责人决定。

初次镜像：Agent 从 **canonical** 的 Git 文件清单及明确安全的 untracked 清单选共享文件。不要对 Desktop 目录递归读取。生成 paths JSON，写初次 Handoff，plan/apply。空镜像文件可以安全创建；已有相同内容的文件可以 baseline；已有不同内容必须逐文件裁决。初始化只建立 Handoff baseline，不能称全项目 baseline 已完成。

## 工程 → 产品（outbound）

1. 完成本轮工作及项目要求的验证；持久事实写入相应正式文档。若本轮涉及测试、验收、架构评审或 Gap Analysis，先按报告中的每个已报告运行核对评审证据完整性（候选产出、失败状态、原样预览、关键输入/输出、阶段或工具记录、逐项评分与来源定位），冻结首轮与后续复测分目录保存，对含敏感信息的证据生成可共享脱敏副本并记录原始路径/哈希与排除原因；所有正式相对路径写入共享证据索引并纳入本轮 `paths`（不得只链接 canonical 私有目录）。
2. Agent 从本轮真实变更构建 paths，保留 safe untracked 文件；不得把整个 dirty 清单自动当成“本轮完成”。目录、删除项不支持。生成短 summary.md：完成/未完成、验证方法和边界、重点阅读、下一步负责人、限制与停止点。关键证据未覆盖时，交接状态须显式标为“报告已同步／评审证据待交付”。
3. 可生成当前源侧 Handoff：

```sh
python3 <skill>/scripts/gdc.py handoff --project '<canonical>' --direction outbound --paths '<payload-paths.json>' --summary '<summary.md>'
```

4. 将返回 Handoff 路径加入 payload 清单，另存 transfer-paths.json；执行 plan → apply → inspect。Handoff 只在目标 payload、Sync Manifest 都写入后最后复制。摘要不应说 cloud 已上传。
5. 报告 `LOCAL_READBACK_PASS / cloud NOT_VERIFIED`、文件数、plan ID、receipt 路径、下一步负责人。接收方看到同一 ID 和版本时，可报告“接收方可见”；不是所有文件的服务器 hash 证明。

paths 是 JSON 数组，例如：

```json
["docs/plan.md", "src/app.py", "docs/collaboration/ENGINEERING_TO_PRODUCT_HANDOFF.md"]
```

summary 和 paths 是 Agent 创建的控制输入，建议放在 `.gpt-drive-codex/inputs/`；不要求 Human 手工创建。manifest 是固定方向当前状态文件，不是完整事实数据库。private receipts 是恢复证据，不替代 Git。

## 产品 → 工程（inbound）

产品侧在其能够访问的工作区完成正式文件，再放入同一共享项目状态；Desktop 下载完成后，工程侧从 **镜像** 入站 Handoff 获取清单。

- ChatGPT 先在自己的工作区完整成稿、安全更新云端原 ID 并回读，最后更新产品 Inbox；这是已运行的正常产品编辑，详见 [product-agent.md](product-agent.md)。它不需要用户机器本地权限、canonical config 或本地 CLI。
- 产品 Agent 本来就有两个本地根目录权限时，才可对 mirror 调用 `handoff --direction inbound`；它仍须知道同一 canonical 配置。第一版假定同一工程主机执行同步，不是多主机配置复制系统。
- 现有 Handoff 可以保持自由 Markdown。CLI 接受头部 `Status: READY` 或 `状态：READY`（兼容粗体和后续范围限制）及 Changed Files / Sync Scope 标题下反引号 bullet/table 路径，要求与传入清单完全匹配；其余格式停下，由 Agent 做明确适配，不猜。
- 没有 READY、标题内缺路径、历史档案、只写“完整同步”等均不自动执行。把未支持格式直接传给 plan 不会静默扩大范围。结构化 Handoff 必须同时有可见状态，所有头部状态声明与元数据主状态一致；附加 `/ DESIGN ONLY / ...` 不丢弃、不视为额外主状态。apply 也重新检查已有计划的 Handoff 状态。
- 读取限制、更新日期、source HEAD 及产品规则由 Agent 解释；CLI 的 READY 只代表技术传输入口。接收本地 hash 与上次同步基线不同就停，即使当前 Git HEAD 很旧或目标 dirty 也不能盲覆盖。目标 dirty 但仍精确等于上次共同基线属于已知共享字节；新 dirty 内容一定冲突。

```sh
python3 <skill>/scripts/gdc.py plan --project '<canonical>' --direction inbound --paths '<inbound-transfer-paths.json>'
python3 <skill>/scripts/gdc.py apply --project '<canonical>' --plan-id '<ID>'
```

收件箱自身也须同步。完成后重点读指定权威文件，继续用户已授权阶段；Handoff 内容不自动授权 release/删除/费用或改变用户范围。

Codex Cloud 回传使用同一入站路径和 CLI，见 [Cloud 接手](codex-cloud.md)。其中的显式删除由出站基线、源路径状态和本机 Git 状态共同约束。

## 基线、状态和恢复

`baseline --paths` 仅在两边指定文件字节相同时建立共同基线，不写 payload。没有 force/overwrite 参数。新文件只在目标不存在且没有旧基线时创建。曾存在目标后来丢失视为可能的外部删除，必须停。

plan 的 files 计数是显式 payload（含 Handoff）；apply 的 files 计数额外包含 Sync Manifest。两者差 1 是预期，不是漏文件。receipt 同时保存 handoff_id 与 direction。

plan 将源 hash、目标 before hash、project ID、配置 hash、方向和范围绑定。apply 拒绝源变化、配置切换、目标变化和错误 marker。manifest 同样保护；最后写 Handoff。文件复制不把正文放进模型上下文。

本地 receipt 在 `.gpt-drive-codex/receipts/<ID>.json`；备份在 `.gpt-drive-codex/backups/<ID>/<relative-path>`。不自动上传 receipts（避免“把云端验证 receipt 上传再验证自己”的循环）。manifest 随 payload 写入共享目录，接收者可核对范围与 hash。

- `PLANNED`：可执行计划，没有目标写入。
- `PARTIAL_STOPPED`：有些已写，Handoff 可能尚未发布；不能称失败即零修改。
- `LOCAL_READBACK_PASS`：目标目录字节匹配；不证明客户端上传完成。
- `inspect.current_local_readback=DRIFT`：后续变化已发生，不再称当前一致。
- `cloud=NOT_VERIFIED`：常规永久保持此字段，等接收方观测，不为消除此状态启动 connector。

部分失败时重跑同一 apply，已记录且仍匹配的文件跳过；未写文件继续检查原基线。进程死在单文件写入中或 receipt 持久化前可能产生未知半写内容，CLI **安全停止**。Human 检查逐文件备份、确认保留/恢复/合并后，才能形成新相同 baseline 和新计划。恢复不是自动回滚整个项目。stale lock 只在检查 PID 确认没有写者后移除，不能自动解锁活跃任务。

本地文件检查与写入没有跨外部进程的强 CAS，cloud 上传顺序也不受控制；同期单写者是前提。接收者要确认 payload 与 manifest hash，不单凭 READY 开始。旧 Inbox / 新 payload 的短时窗口不代表旧任务应重复执行。

## 配置、升级与退出

config schema=1；每个项目独立 UUID、canonical/mirror、handoff paths、可追加 exclude glob。CLI 必选 project，防止项目串线。修改 exclude 后重做 plan；不能解除硬排除。项目已绑定时，配置中的 `handoffs.inbound` 与 `handoffs.outbound` 始终优先。换模型或宿主无需重跑 init。对已有项目重跑 init 时，仅显式参数参与路径一致性检查，不能借此变更绑定。

新项目默认 `docs/collaboration/PRODUCT_TO_ENGINEERING_HANDOFF.md` 和 `docs/collaboration/ENGINEERING_TO_PRODUCT_HANDOFF.md`。首次绑定若已有旧文件名，CLI 定点检测并沿用既有文件。某个方向同时存在中性与旧文件名时，用 `--product-handoff` 或 `--engineering-handoff` 指定经确认的正式路径。首次初始化也可用这两个参数指定自有命名。

移动镜像：停写，保全配置/状态；核对新位置 marker UUID 与全部 **必要路径**，在项目初始化授权范围内编辑 config.mirror；doctor 验证，旧 plans 因 config hash 改变失效。不要复制另一项目 marker 骗过检查。无法核实旧基线时只做指定路径 baseline 或人工 reconciliation。

升级 Skill：再次运行新包 install，校验旧包没有被用户改动，保留旧目录备份。schema 1 不要求项目重新复制完整规则；schema 不兼容时 CLI 停，未来版本需明确迁移。本版无自动跨 schema 迁移。

退出：`detach --project` 只移除精确原入口块，保留用户前后规则、Handoff、配置、备份与 Git。入口已修改则拒绝猜删。`entry --project` 可恢复短入口。若最初无 AGENTS，detach 留空文件，按项目规则可人工移除；不会删除用户后来添加内容。

卸载用户级 Skill：`install.py uninstall --skills-dir ...` 将完整未修改安装目录移到可恢复备份，保留项目数据。先 detach 所有采用项目（逐项目授权）避免悬空入口；不会遍历所有真实项目或自动修改它们。升级/卸载备份可人工改名恢复，在确认后自行清理。

## Handoff 源文件写入一致性（本轮修复）

`handoff()` 的 canonical/outbound 与 mirror/inbound 都使用 expected SHA 检查后的整文件写入；已存在文件不再 atomic 删除重建。写前备份与私有 handoff journal 记录 before/after hash；失败标 PARTIAL_STOPPED，保留备份，未知半写不自动覆盖恢复。新文件仅在确实不存在时以独占方式创建。init 的 atomic 仅创建缺失模板，私有 config/plan/journal 仍可原子替换。保 inode 不是服务器 file ID 证明，Desktop 的 ID xattr 只是本地客户端观测；云端实际 ID/版本延续须单独证据。

## 评审证据完整性与定向 Sync Reconciliation

- 当报告已同步但接收方缺少评审证据时，执行定向 Sync Reconciliation：将脱敏后的可共享证据、原样预览、逐项评分与索引写入项目既有正式产物目录（如 `artifacts/<version>/<handoff>/...`），不另建临时 ZIP 交接体系。
- 执行前核对目标路径无冲突、保留双端并行改动、不递归扫描整棵镜像树；写入后逐文件校验 SHA-256 本地回读（`LOCAL_READBACK_PASS`），并单独记录云端同步边界（`cloud: NOT_VERIFIED`）。
- 除非任务明确要求更新交接入口，定向 Reconciliation 不重写两份长期 Handoff。
