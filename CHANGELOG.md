# Changelog

## 0.3.0 — 2026-12-03

- Codex Cloud 使用正式 Handoff 和已有出站清单从私有 Drive 取得指定工程版本，并在已有入站 Handoff 中声明变更。
- 本机入站仍用 `plan → apply`。云端回传逐路径校验源 SHA-256、出站基线和 Git 工作区，显式删除保留备份，重命名按旧路径删除与新路径新增接收。

## 0.2.1 — 2026-11-30

适配 DeepSeek Harness：支持以标准 Agent Skills 目录包安装到项目 `.dsh/skills`、DSH 用户 home 的 `skills`，或共用的 `.agents/skills`。补充 DSH 调用、项目发现优先级、运行权限和不修改 DSH profile/凭据的边界。

同步已安装副本中较新的评审证据完整性与定向 Sync Reconciliation 规则。自动化验证覆盖 DSH 用户目录安装、Skill 身份和安装后 CLI；DSH 界面的实际发现与调用由 DSH 侧负责人验证。

## 0.2.0 — 2026-11-25

研发方可由不同开发 Agent 接任，共用同一 Skill 包、项目配置和交接协议。补充 Codex、Claude Code、Google Antigravity 和接入 DeepSeek 等模型的宿主加载方式，以及无本机镜像权限时的交接方式。

新项目默认按产品和研发角色命名两个 Handoff。已有配置及旧文件名继续有效。首次绑定发现同一方向的两个候选文件时，请显式指定正式路径。

## 0.1.0 — 2026-10-14

从实际双向长期 Handoff、manifest 定点同步、基线冲突保护与分层回读证据提炼独立 Skill。加入项目绑定、幂等初始化、可移除入口、无网络 CLI、写前复查、部分失败 journal、恢复备份与可恢复安装/卸载。

Google Drive Desktop 是正式传输主路径；Google Drive skill 仅明确授权的紧急补丁。未增加同步服务、数据库或后台任务。停止在 Human 验收，未安装到真实项目或全局环境。

## 0.1.0 集中整改 — 2026-10-15

不改版本/schema 或架构。修复正文/元数据状态一致性与旧计划重查、源长期 Handoff 保 inode 写前复查/备份/journal；加入初始化 Git 私有状态排除检查及显式 --protect-private。补充不同权限条件下的产品写回说明，区分工程同步、正常产品编辑和工程应急补丁。原 34 项保留，总计 52 项通过。
