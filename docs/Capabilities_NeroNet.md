# NeroNet 2.3.3 兼容说明

本 Fork 基于 rytte/astrbot_plugin_qq_enhance 1.16.1 (b9fc009)；保留 AGPL-3.0 许可证及原作者信息。
修改日期：2026-12-29。仅验证 NeroNet 2.3.3 + OneBot v11，未将其他版本视为兼容版本。

## 契约来源及限制

- NeroNet 2.3.3 Linux 实机 API 终端提供了实现标识、参数说明和已实现动作列表；参考 [NeroNet 官方仓库](https://github.com/RinkaSK/NeroNet) 的 KNOWN_LIMITS、AstrBot 对接说明。
- 运行时以明确的 Provider 契约与当前客户端 get_supported_actions 的交集为准。发现失败时保守降级到基本状态/本地能力；不会扩大 NeroNet 动作权限。
- 已实现动作不等于已授权，也不等于对每种消息、QQ 版本、账号及群权限进行实测。
- 不支持单向好友列表、最近联系人、原版忽略通知接口等；不将转为永久群文件误称为转发。群扩展资料是普通资料的别名。
- 群消息反应仅在群聊；消息 ID 操作需要经 get_msg 验证当前会话。群主解散群、未证实的参数或 OCR 本地文件不支持。
- 转发资源 ID 用 id，数字消息编号用 message_id；历史锚点不能混用。发送降级不重复发送。禁止向普通成员开放跨会话操作。

## 部署

安全配置示例：neronet-safe-profile.json。安装前合并至 AstrBot 的 data/config/astrbot_plugin_qq_enhance_config.json（新装时可直接使用）。示例关闭自动事件回复、红包触发、群唤醒继承、跨会话发送、危险群管理、重复网页浏览及敏感媒体/历史工具，保留原有的 AstrBot 唤醒入口。按需要逐项开启，不能绕过 NeroNet 的权限。

原项目仍支持 NapCat / SnowLuma；本 Fork 不修改协议端或 QQ 客户端。
若实际连接拒绝 get_version_info 或 get_supported_actions，请检查节点动作权限；不能以仿冒实现或开启全部权限解决。
