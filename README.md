# GPT Drive Codex

把已运行的双向 Handoff 和 Google Drive Desktop 协作方式封装成独立 Skill。版本 **0.3.0**。研发方是可交接的项目角色，可由 Codex、Claude Code、Google Antigravity、DeepSeek Harness（DSH）或其他具备所需权限的开发 Agent 担任。

本机通过 Google Drive Desktop 定点同步。用户明确交给 Codex Cloud 时，云端使用自己的 Drive 工具完成接手和回传。其余本机绕过 Desktop 的连接器操作按紧急补丁流程处理。产品侧在 Chat 工作区成稿后，更新 Drive 原文件并回读。

## 安装一次

解压 [0.3.0 Skill 包](dist/gpt-drive-codex-skill-0.3.0.zip)，在解压目录执行安装器。以 Codex 用户级安装为例：

```sh
python3 gpt-drive-codex/scripts/install.py install --skills-dir "$HOME/.agents/skills"
```

这只安装 Skill 文件夹，不改全局 AGENTS 或用户其他项目。安装后开新会话；若未发现，重启 Codex。在 Codex 使用 `$gpt-drive-codex` 可显式调用。Claude Code、Antigravity 和其他宿主使用同一个包，按各自的发现目录加载。运行同步时，宿主须能执行 Python 与 Git 并访问项目和 Desktop 镜像。见 [各宿主加载方式](skills/gpt-drive-codex/references/workflow.md#在研发-agent-中加载)。

DeepSeek Harness 使用同一目录包。安装到 DSH 用户目录：

```sh
python3 gpt-drive-codex/scripts/install.py install --skills-dir "$HOME/.dsh/skills"
```

也可以安装到项目 `.dsh/skills/` 或共用的 `.agents/skills/`。DSH 侧负责人负责实际安装和界面验证；本 Skill 不修改 DSH profile、插件或凭据。加载方式见 [DeepSeek Harness 适配](skills/gpt-drive-codex/references/deepseek-harness.md)。

## 新项目首次使用

先安装并登录 Google Drive Desktop，选定该项目的本地镜像目录。然后对 Agent 说：

> 使用 $gpt-drive-codex，为当前项目初始化协作。canonical 是……，Google Drive Desktop 项目文件夹是……。保留现有规则和文档。

Agent 会检查路径及私有状态 Git 排除、建立项目绑定、双向长期 Handoff 和项目短入口。缺少忽略规则时，可在已授权初始化范围内用 `--protect-private` 追加专用规则；已跟踪私有文件不自动清理。它会生成初次安全文件清单；已有不同版本先做冲突判断。无需 Human 打 ZIP 或写 JSON。新项目默认使用 `PRODUCT_TO_ENGINEERING_HANDOFF.md` 与 `ENGINEERING_TO_PRODUCT_HANDOFF.md`；现有项目继续使用配置中登记的路径。切换研发 Agent 可直接沿用这份配置。

手动检查命令（将路径换成自己的）：

```sh
python3 "$HOME/.agents/skills/gpt-drive-codex/scripts/gdc.py" doctor --project '/实际/canonical项目路径'
```

## 日常只需一句话

工程 → 产品：

> 把当前工作 Handoff 给 ChatGPT。

产品 → 工程：

> 从 Google Drive Desktop 本地项目文件夹读取最新产品侧 Handoff，按其范围继续开发。

Agent 会读取当前 Handoff、生成 Changed Files 清单、计划和定点同步，报告完成、剩余问题及下一步负责人。ChatGPT 不需要用户电脑文件权限：它读取共享工程 Handoff，在 Chat 工作区修改完整正式文件，检查并更新 Drive 原 ID、回读，最后更新产品长期 Handoff；当前研发 Agent 再从 Desktop 定点接收。正常产品编辑与工程同步的紧急 Connector 补丁分开，详见 [产品侧流程](skills/gpt-drive-codex/references/product-agent.md)。

## 怎样判断成功

- `CONFIG_OK`：项目绑定、短入口和私有排除检查通过；无 Git 时仅确认持久规则，建库后再查有效 Git 排除，不证明客户端已同步。
- `LOCAL_READBACK_PASS`：明确文件在目标本地目录的 hash 匹配。
- `cloud: NOT_VERIFIED`：正常且诚实的状态。Desktop 仍可能在下载/上传；接收方实际看到相应 Handoff ID 与文件版本后，另记可见结果。
- `STOPPED` / `PARTIAL_STOPPED`：停止覆盖，保留已写进度与备份。把具体冲突交给 Human 决策，不以“最新”猜输赢。

同步仅处理显式路径，排除 `.git`、密钥和私有会话。首次 baseline、恢复和变更项目路径采用明确的独立操作。Codex Cloud 可按[云端接手流程](skills/gpt-drive-codex/references/codex-cloud.md)回传编码与测试结果。云端交接显式声明删除时，本机核验出站基线和未提交改动，并保留备份。

## 升级、配置与卸载

升级：用新版包重复安装命令，旧版本自动留可恢复备份；若安装文件被改过则停止。项目 config 独立于 Skill，不需逐项目复制完整规则。

配置：canonical 中 `.gpt-drive-codex/config.json` 保存 mirror 与角色路径；机器路径不共享。移动路径需先停写、核对项目 UUID，再修改配置并 doctor；旧计划失效。

退出某项目：让 Agent 执行 `detach --project ...`，只移除本工具短入口，保留用户规则、Handoff、配置和备份。`entry --project ...` 可恢复入口。

卸载 Skill（先退出采用它的项目，避免悬空入口）：

```sh
python3 skills/gpt-drive-codex/scripts/install.py uninstall --skills-dir "$HOME/.agents/skills"
```

卸载将安装目录移到可恢复备份，不遍历或修改其他项目。需要具体 CLI 参数时见 [操作协议](skills/gpt-drive-codex/references/workflow.md)。

## 构建与验证

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
python3 scripts/package.py
```

构建生成 Skill 和项目源码 ZIP，校验值见 [SHA-256](dist/SHA256.json)。

[0.3.0 验证记录](docs/VALIDATION.md) · [变更记录](CHANGELOG.md)
