# DeepSeek Harness 适配

DeepSeek Harness（DSH）使用标准 Agent Skills 目录包，因此本 Skill 不需要 DSH 专用插件或自定义 profile 配置。保留完整的 `gpt-drive-codex/SKILL.md`、`references/` 和 `scripts/`，不要只复制正文。

## 安装位置

| 范围 | 推荐目录 | 说明 |
| --- | --- | --- |
| 当前项目的 DSH 专用目录 | `<project>/.dsh/skills/gpt-drive-codex/` | DSH 项目级发现优先级最高 |
| 当前项目的通用目录 | `<project>/.agents/skills/gpt-drive-codex/` | 适合已有 Agent Skills 项目 |
| DSH 用户目录 | `<DSH home>/skills/gpt-drive-codex/`；本机默认是 `~/.dsh/skills/` | 供所有 DSH 项目使用 |
| 通用用户目录 | `~/.agents/skills/gpt-drive-codex/` | Codex 与 DSH 共用同一份安装 |

用户级安装示例：

```sh
python3 gpt-drive-codex/scripts/install.py install --skills-dir "$HOME/.dsh/skills"
```

DSH 只发现直接位于 Skill 根目录下的目录包和扁平 Markdown，不递归查找更深层 `SKILL.md`。同一项目应保留一份权威安装，避免多个根目录中的同名 Skill 因优先级产生困惑。安装、卸载和项目准入由 DSH 侧负责人执行；本 Skill 不修改 DSH profile、插件配置或凭据。

## 调用

模型可通过 DSH 的 `skill` 工具加载：

```text
skill({ name: "gpt-drive-codex" })
```

用户也可以直接说明“使用 gpt-drive-codex 初始化协作/读取 Handoff”。具体界面菜单和快捷入口由当前 DSH 版本决定，不假定固定的斜杠命令。

## 运行前提

- DSH Agent 能读取 canonical 项目和 Google Drive Desktop 本地镜像。
- 需要同步的会话能执行 Python 3.9+ 与 Git；只具备聊天或代码工作区权限时，由有本机权限的研发 Agent 执行 Desktop 同步。
- 项目绑定仍以 canonical 根目录的 `.gpt-drive-codex/config.json` 为准；换宿主不重跑 init，也不复制其他项目的配置。
- 不通过 DSH 绕过项目授权、敏感文件排除、同期单写者约定或 Human 验收。

## 验证边界

本仓库的自动化检查验证安装器能把标准目录包安装到 DSH 用户目录、`SKILL.md` 身份有效且 CLI 可执行。DSH 界面是否显示该 Skill、模型能否自动选择它，以及实际文件/Desktop 权限，需在 DSH 会话中由 DSH 侧负责人验证。
