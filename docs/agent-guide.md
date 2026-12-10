# Agent 使用说明：BH2017（V1.9 专属速查）

> 通用离线构建器底座与完整 Agent 构建/安装流程已统一迁移至总仓：**[BH-LOCRENASCI-Builder 通用 Agent 使用说明](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)**（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)）。

## 1. 先与用户确认版本

当前仓库对应 **2017 版（崩坏3 V1.9 国服）**。动手前请先向用户确认：要玩的是 **2017（V1.9）** 还是 **2018（[BH2018-LOCRENASCI](https://github.com/ClearwSea/BH2018-LOCRENASCI) V2.4）**，以及是否只需构建游玩。

## 2. 2017 版专属材料清单

- **通用底座**：从 [BH-LOCRENASCI-Builder Releases](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases) 下载 `BH-LOCRENASCI-Builder-Base-Windows-x64.zip`（旧 V0.1.7 底座用户请先保留原 `user-data/` 再迁移）。
- **2017 构建主包与补充包**：从 [BH2017-LOCRENASCI Releases](https://github.com/ClearwSea/BH2017-LOCRENASCI/releases) 获取最新 `BH2017-LOCRENASCI-Builder-Main-v*.zip` 与对应 `BH2017-LOCRENASCI-Supplements-v*.zip`。
- **用户自备原始输入**：
  - **1.9 国服客户端 APK**（第三方参考视频：[BV1UU4u6yE8R](https://www.bilibili.com/video/BV1UU4u6yE8R/)）
  - **2.4 参考客户端 APK（体验版）**（第三方参考视频：[BV1zJ411N7Qz](https://www.bilibili.com/video/BV1zJ411N7Qz/)）
  - **7.x PC Windows `StreamingAssets`**（直接包含 `Audio/` 与 `Video/`；第三方参考视频：[BV1xCpPezEeM](https://www.bilibili.com/video/BV1xCpPezEeM/)）
- **最终产物**：`崩坏3·2017 独立版.apk` + 同次构建生成的 `client-videos.zip`。

其余网络测速、ARM32 兼容、磁盘空间、签名密钥、存档备份与故障排查步骤，请直接遵循总仓的 [通用 Agent 使用说明](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)；源码开发约定仍见本仓 [AGENTS.md](../AGENTS.md)。
