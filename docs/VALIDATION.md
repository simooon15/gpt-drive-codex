# GDC 0.3.0 验证记录

## 真实 Codex Cloud 往返验收

2026-12-03 使用本项目的 0.2.1 版本，在独立克隆和私有 Drive 测试目录中完成实测。Mac 用 0.2.1 的出站流程发布，Codex Cloud Default environment 从 Drive 按清单取回 14 项并核对原始字节。在 Linux 云工作区新增回归测试，编译成功并通过 57 项测试。云任务更新测试文件与入站 Handoff 的原 Drive ID，在原 ID 上重命名 README，将 CHANGELOG 移入垃圾箱并新增测试证据。

Mac 用 0.3.0 对实际回传先执行冲突测试。预先放入的未提交测试文件改动触发 `SYNC_CONFLICT_BASELINE_OR_DESTINATION_CHANGED`，原字节保留，尚未写入证据文件。将测试改动保存在试验目录并恢复试验基线后，`plan → apply → inspect` 接收全部路径，确认删除备份和接收字节，本机编译和 57 项测试通过。0.3.0 保留云端写成的回归测试，发布候选的自动测试共 60 项。

本次云端与 Mac 通过 Drive 交换文件，验收期间 Mac 保持在线。试验性文档改名与删除限定在独立克隆。实际云任务、Drive 回读、Mac receipt 和编译日志属于独立验收证据。
