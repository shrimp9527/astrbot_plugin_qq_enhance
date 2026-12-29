from __future__ import annotations

import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

from ..catalog import OperationSpec
from ..errors import QQToolError
from .base import Capability, EncodedMedia, LocalMedia, VersionInfo
from .common import HISTORY_OPERATIONS, prepare_common_action


class NeroNetProvider:
    """OneBot v11 contract from NeroNet 2.3.3's documented API terminal.

    This fork adds NeroNet support without spoofing a different provider or
    changing NeroNet action permissions. Unknown versions fail closed.
    """

    id = "neronet"
    display_name = "NeroNet"
    contract_version = "2.3.3"
    supported_versions = "2.3.3"
    _send_actions = {
        "qq_send_message.send": {"send_group_msg", "send_private_msg"},
        "qq_send_forward.send": {"send_group_forward_msg", "send_private_forward_msg"},
    }
    _unsupported_fields = {
        "qq_account_manage.set_profile": {"company", "email", "college"},
        "qq_group_member_manage.title": {"duration"},
        "qq_group_manage.avatar": {"cache"},
        "qq_notice.send": {"title"},
        "qq_media.ocr": {"path", "base64", "media_ref"},
    }
    _limitations = {
        "qq_group_info.detail_ex": ("get_group_info_ex 与 get_group_info 等同，不提供额外资料",),
        "qq_group_history.list": ("可用 message_id 或真实 message_seq，不能同时提供",),
        "qq_friend_history.list": ("可用 message_id 或真实 message_seq，不能同时提供",),
        "qq_message_manage.reaction_add": ("仅群消息可贴表情",),
        "qq_message_manage.reaction_remove": ("仅群消息可取消表情",),
        "qq_media.ocr": ("只接受收到的图片 file 标识或公开 HTTP(S) URL",),
        "qq_send_message.send": ("不支持 contact、share、location、markdown 或 poke 消息段", "引用和 @ 可能被协议端降级；音乐须配置签名",),
        "qq_send_forward.send": ("合并转发最多三层；不支持引用、语音和戳一戳节点",),
        "qq_group_manage.leave": ("不允许经插件解散群",),
        "qq_media.get_image": ("仅使用协议端返回的图片信息或 URL，不把本地路径转为可读取资源",),
        "qq_media.convert_record": ("转换依赖协议端 FFmpeg；不保证生成的文件可跨服务读取",),
    }

    def __init__(self, available_actions: frozenset[str] | None = None) -> None:
        contract = Path(__file__).resolve().parents[1] / "contracts" / "neronet_v2_3_3.json"
        known_actions = frozenset(json.loads(contract.read_text(encoding="utf-8"))["actions"])
        self.actions = known_actions if available_actions is None else known_actions & available_actions
        self._known_actions = known_actions

    def matches(self, info: VersionInfo) -> bool:
        return info.implementation.casefold() == "neronet"

    def validate_version(self, info: VersionInfo) -> None:
        if info.version != self.contract_version or info.protocol_version != "v11":
            raise QQToolError("unsupported_version", "仅验证 NeroNet 2.3.3（OneBot v11），其他版本需重新核对契约")

    def restrict_actions(self, response: Any) -> NeroNetProvider:
        if not isinstance(response, list) or any(not isinstance(a, str) for a in response):
            raise QQToolError("response_invalid", "NeroNet get_supported_actions 返回格式无效")
        return NeroNetProvider(frozenset(response))

    def capability(self, spec: OperationSpec) -> Capability:
        if spec.operation_id == "qq_group_files.transfer":
            return Capability(False, "NeroNet trans_group_file 表示转为永久文件，不等同于转发")
        required = self._send_actions.get(spec.operation_id, {spec.action} if spec.action else set())
        if required - self.actions:
            absent = required - self.actions
            reason = "未实现" if absent - self._known_actions else "当前连接未开放"
            return Capability(False, f"NeroNet {reason}：" + "、".join(sorted(absent)))
        return Capability(True, limitations=self._limitations.get(spec.operation_id, ()))

    def validate_parameters(self, spec: OperationSpec, params: dict[str, Any]) -> None:
        self.capability(spec).require()
        op = spec.operation_id
        rejected = self._unsupported_fields.get(op, set()) & params.keys()
        if rejected:
            raise QQToolError("invalid_parameters", "NeroNet 不支持参数：" + "、".join(sorted(rejected)))
        if op in HISTORY_OPERATIONS and {"message_id", "message_seq"} <= params.keys():
            raise QQToolError("invalid_parameters", "历史查询只能提供 message_id 或 message_seq 之一")
        if op == "qq_group_manage.leave" and params.get("is_dismiss"):
            raise QQToolError("invalid_parameters", "NeroNet 插件不支持解散群")
        if op == "qq_media.ocr" and "file_id" in params:
            value = params["file_id"]
            if (not isinstance(value, str) or not value or len(value) > 4096
                or PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()
                or ":" in value or ".." in PurePosixPath(value).parts or "\\" in value):
                raise QQToolError("invalid_parameters", "file_id 必须是 QQ 图片标识，不能是文件路径或 URL")
        if op == "qq_send_message.send":
            unsupported = {"contact", "share", "location", "markdown", "poke"}
            for component in params.get("components", []):
                if isinstance(component, dict) and component.get("type") in unsupported:
                    raise QQToolError("invalid_parameters", f"NeroNet 不支持发送 {component['type']} 消息段")
        if op == "qq_send_forward.send":
            for node in params.get("nodes", []):
                if not isinstance(node, dict):
                    continue
                for component in node.get("components", []):
                    if isinstance(component, dict) and component.get("type") not in {"text", "face", "image", "video", "file", "at", "json"}:
                        raise QQToolError("invalid_parameters", "NeroNet 合并转发不支持该消息段")

    def media_input(self, spec: OperationSpec) -> Literal["local_file", "remote_image"]:
        return "remote_image" if spec.operation_id == "qq_media.ocr" else "local_file"

    def prepare_action(
        self, spec: OperationSpec, params: dict[str, Any], *,
        page_size: int, resolved_media: str | None = None,
    ) -> tuple[str | None, dict[str, Any]]:
        self.validate_parameters(spec, params)
        op = spec.operation_id
        if op == "qq_forward_get.get":
            # NeroNet uses an integer message ID or a distinct opaque forward ID.
            return spec.action, ({"message_id": params["message_id"]}
                                 if "message_id" in params else {"id": params["res_id"]})
        result = prepare_common_action(spec, params, page_size=page_size, resolved_media=resolved_media)
        if op == "qq_private_files.url":
            result.pop("user_id", None)
        elif op == "qq_group_request.list":
            result.pop("group_id", None)
        elif op == "qq_group_files.delete":
            result.pop("busid", None)
        elif op == "qq_group_files.move":
            result["parent_directory"] = result.pop("current_parent_directory")
            result["target_directory"] = result.pop("target_parent_directory")
        return spec.action, result

    def local_media(self, spec: OperationSpec, data: Any) -> LocalMedia | None:
        # QQ file identifiers and paths belong to the separate NeroNet service.
        return None

    def encoded_media(self, spec: OperationSpec, data: Any, params: dict[str, Any]) -> EncodedMedia | None:
        return None

    def sent_random_history_action(
        self, send_action: str, send_params: dict[str, Any], message_id: int
    ) -> tuple[str, dict[str, Any]] | None:
        if send_action == "send_group_msg":
            action, target = "get_group_msg_history", {"group_id": send_params["group_id"]}
        elif send_action == "send_private_msg" and "group_id" not in send_params:
            action, target = "get_friend_msg_history", {"user_id": send_params["user_id"]}
        else:
            return None
        if action not in self.actions:
            return None
        return action, {**target, "message_id": message_id, "count": 1, "reverse_order": True}
