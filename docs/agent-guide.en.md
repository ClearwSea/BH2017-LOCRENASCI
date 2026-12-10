# Agent Guide: BH2017 (V1.9 Quick Reference)

> The universal offline builder base and full Agent workflow have moved to the shared builder repository: **[BH-LOCRENASCI-Builder Universal Agent Guide](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)** ([简体中文](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)).

## 1. Confirm Target Version First

This repository targets **2017 Edition (Honkai Impact 3rd CN V1.9)**. Before starting, always confirm with the user whether they want **2017 (V1.9)** or **2018 ([BH2018-LOCRENASCI](https://github.com/ClearwSea/BH2018-LOCRENASCI) V2.4)**.

## 2. 2017-Specific Inputs

- **Universal Base**: Download `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` from [BH-LOCRENASCI-Builder Releases](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases) (migrate `user-data/` if upgrading from legacy V0.1.7).
- **Main & Supplemental Packages**: Download `BH2017-LOCRENASCI-Builder-Main-v*.zip` and the matching `BH2017-LOCRENASCI-Supplements-v*.zip` from [BH2017-LOCRENASCI Releases](https://github.com/ClearwSea/BH2017-LOCRENASCI/releases).
- **User-Provided Original Inputs**:
  - **CN 1.9 Client APK** (third-party reference video: [BV1UU4u6yE8R](https://www.bilibili.com/video/BV1UU4u6yE8R/))
  - **CN 2.4 Reference Client APK** (third-party reference video: [BV1zJ411N7Qz](https://www.bilibili.com/video/BV1zJ411N7Qz/))
  - **7.x PC Windows `StreamingAssets`** (directly containing `Audio/` and `Video/`; reference video: [BV1xCpPezEeM](https://www.bilibili.com/video/BV1xCpPezEeM/))
- **Outputs**: `崩坏3·2017 独立版.apk` + same-build `client-videos.zip`.

For network checks, ARM32 requirements, disk space, signing keys, save backups, and troubleshooting, follow the [Universal Agent Guide](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md).
