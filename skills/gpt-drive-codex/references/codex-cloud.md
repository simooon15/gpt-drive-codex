# Codex Cloud 接手

只有用户明确指定项目和授权云端接手时使用。Mac 按现有绑定通过 Desktop 收发。云端使用该任务已有授权的 Drive 文件工具，按项目相对路径还原隔离的工作目录。同期只安排一个写入者。

## 本机发布指定版本

1. 从用户指定的 canonical Git 提交确定可共享的构建输入。用干净的版本核对每个输入的字节，明确列出源码、锁文件、构建与测试脚本及必要文档。照常通过 `handoff → plan → apply` 发布，出站 Handoff 写明 Git 提交、构建和测试命令、授权范围及停止点。
2. 交给云任务同一私有项目的 Drive 文件夹、出站 Handoff ID 和 plan ID。已有 `GPT_DRIVE_CODEX_OUTBOUND_SYNC.json` 的相对路径、哈希和字节数标识该轮输入。目录原有 marker 标识项目和两个 Handoff 路径。保持本轮出站清单有效，直到本机正式接收。
3. 云端按相对路径逐级定位唯一文件，检查项目 marker、出站清单与 Handoff 的 ID、方向和 READY 状态。下载清单中列出的原始文件到隔离目录，逐项核对 SHA-256 和字节数后再开始工作。存在同名文件、原始字节无法取得、版本不匹配或权限不足时停止。该流程按文件字节传输，新增可执行位、符号链接、目录替换和仅大小写变化的重命名需要按项目规则单独处理。

在 Default environment 实测可使用 Google Drive 的 `list_folder_page` 和 `fetch`。对普通存储文件按已观察的 file ID 读取，使用 `download_raw_file: true` 和 `include_base64: false`，将返回的文件引用物化到云工作目录后再校验。写回使用 `update_file` 的 `file_uri` 替换既有原始文件字节，改名使用同一动作的 `name`，新增用 `upload_file`，可恢复删除用 `trash_file`。

## 云端回传

1. 在云工作目录完成编码、构建和测试。按初始输入与实际变更列出 Changed Files，将证据加入同一清单。删除仅限本轮出站清单中已存在且获授权的路径。重命名列出旧路径与新路径。
2. 写前按已观察到的 Drive ID、父目录与版本核对全部目标，已有文件保持原 ID 更新字节，新路径先确认没有同名文件。删除移入 Drive 垃圾箱。重命名优先按原 ID 更新名称或父目录。完成后按活动路径回读原始字节并验 SHA-256，确认删除路径已从活动目录退出。在此期间保持原 Inbox 不变。
3. 最后用原 ID 整文件更新 marker 指定的入站 Handoff，再按原 ID 回读。保留 schema 1 元数据、唯一 Handoff ID、项目 ID、`direction: inbound`、`status: READY`、时间和 `changed_files`。正文状态与 Changed Files 须一致。为这次云端回传在同一个 `gdc-meta` JSON 中加入：

   - `cloud_return.base_plan_id` 是本机已发布的出站 plan ID。
   - `cloud_return.file_sha256` 将每个 Changed Files 路径映射到云端回读的 SHA-256 小写十六进制字符串。映射排除 Handoff 自身，显式删除用 JSON `null`。空文件用空字节的 SHA-256。

原 ID 的原始字节写回或校验无法完成时，保留云工作目录和证据，报告具体受阻的文件和能力。已有同名 Handoff 继续作为当前交接入口。

## Mac 正式接收

从绑定的 Desktop 镜像读取新 Inbox，确认 Handoff ID、授权和范围，将整个 `changed_files` 提取为原有 paths JSON，运行 `plan --direction inbound → apply → inspect`。计划校验当前出站清单、本机共同基线、回传数据与 Git 状态。Drive Desktop 尚未同步到预期字节或删除状态时先等同步，出现本机改动则保留并停下。应用时保留备份，并回读修改和显式删除的路径。

用本机仓库实际构建、测试并记录正式纳入状态。云端回读、Desktop 可见、本机应用与构建各自记录。下一轮从正式纳入后的本机状态选择版本。
