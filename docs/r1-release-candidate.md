# DyberPet R1 综合交付候选记录

**状态：工程候选，等待主干整合与看护侧合并。不是正式稳定版，不创建或宣称正式 tag。**

## 1. 候选范围

R1-A 至 R1-G3 包含本地 AI 助手、多模型角色路由、单次屏幕分析、受控桌面操作、成长探索、情绪自主行为、分层装扮、自定义原生角色快速适配、多角色同屏、房间家具与本地伙伴互动。R1-H1 增加 Windows/Linux 多角色性能与资源 soak。

## 2. 性能验收证据

基线源码提交：`1c74ba86b0070c5db2a5472aab0b9aa6c63e4c91`。

| 指标 | Windows Qt（60 秒） | Linux X11（90 秒） | 初始预算 |
|---|---:|---:|---:|
| CPU 单核占用 | 1.46% | 1.70% | ≤90% |
| RSS 增长 | +0.19 MiB | +0.28 MiB | ≤128 MiB |
| 小队 tick p95 | 0.192 ms | 0.248 ms | ≤20 ms |
| 陪伴帧绘制 p95 | 0.066 ms | 0.080 ms | ≤40 ms |
| 房间绘制 p95 | 1.033 ms | 0.964 ms | ≤60 ms |
| UI 定时延迟 p95 | 28.752 ms | 1.328 ms | ≤250 ms |
| 完成的伙伴互动 | 3 | 4 | ≥2 |
| 房间开关循环 | 3 | 3 | 3 |

两平台均通过缓存、资源预算及定时器释放检查。测试角色为 Kitty、ChrisKitty 原始默认帧临时副本和临时合成原生角色。CI 的 offscreen/X11 虚拟显示不是用户物理电脑的 GPU 或多屏性能结论；高帧数原神 MOD、长时间（2小时/过夜）和真实 DPI 仍须实机验证。

## 3. 自动化运行与候选包

- Desktop pet assistant：run `46160924592`，矩阵单测、Qt GUI 与 Windows soak 全部通过。
- Windows portable candidate：run `46160924596`，EXE 构建与 smoke 通过。
- Linux X11 acceptance and portable candidate：run `46160924606`，真实 Qt/X11、90秒 soak、冻结可执行文件与归档均通过。

临时 GitHub Actions 工件（有效期有限）：

- [Windows 便携包（108 MB）](https://github.com/clonetimer/DyberPet/actions/runs/46160924596/artifacts/15269133818)
- [Linux x86_64 便携包（约 114 MB）](https://github.com/clonetimer/DyberPet/actions/runs/46160924606/artifacts/15269546479)
- [Windows 性能报告 JSON](https://github.com/clonetimer/DyberPet/actions/runs/46160924592/artifacts/15269388606)
- [Linux 性能报告 JSON](https://github.com/clonetimer/DyberPet/actions/runs/46160924606/artifacts/15269507456)
- [真实房间窗口截图（X11）](https://github.com/clonetimer/DyberPet/actions/runs/46160924606/artifacts/15269976220)
- [真实伙伴互动截图（X11）](https://github.com/clonetimer/DyberPet/actions/runs/46160924606/artifacts/15269463105)

构建脚本同时在候选包根目录提供 `BUILD_INFO.json`（Linux）或相应构建元信息（Windows）。请以包内记录的 source commit 为准，不要把工件名或 PR 编号当作版本号。

## 4. 明确未完成的实机验收

1. 用户真实 Windows 桌面、多显示器、不同 DPI、任务栏位置、休眠/唤醒。
2. 真实 GPU 环境、长时间 2小时/过夜运行、真实 1000+ 帧二创角色。
3. 用户自行安装的原神等角色的逐姿态换装美术验收。
4. 独立 Live2D 多角色/房间统一接入。
5. 真人用户可用性与无障碍评估。

## 5. 数据与版权边界

- 不随候选包分发未经核验的第三方原神角色图或语音包；用户自行导入的素材仍由用户负责确认使用权。
- 自定义角色素材放在 `res/role/`，升级前应备份；Windows 游戏存档位于便携目录 `data/`，Linux 游戏存档位于用户配置目录。
- 模型连接限定本机回环 HTTP 服务；本地服务仍可能自行记录请求。
- 屏幕分析需逐次预览确认；桌面操作仅固定白名单与用户授权工作区，无任意 Shell/脚本。

## 6. 主干整合状态

R1 采用逐阶段 PR 堆栈。当前 main 基线为 `7d9a740d1148a7e41015f7ebca69ffed41c5a14d`；阶段 PR #99–#106 仍按依赖顺序等待看护侧审核/整合。R1-H 不自行合并 main、不自行创建正式 tag。只有主干整合后重新跑 CI、由看护侧批准，才可制作正式稳定版本。
