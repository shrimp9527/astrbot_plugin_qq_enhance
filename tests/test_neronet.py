from dataclasses import replace

import pytest

from astrbot_plugin_qq_enhance.catalog import OPERATION_MAP, OPERATIONS
from astrbot_plugin_qq_enhance.errors import QQToolError
from astrbot_plugin_qq_enhance.providers import resolve_provider
from astrbot_plugin_qq_enhance.providers.base import VersionInfo


@pytest.fixture
def provider():
    info = VersionInfo.from_response(
        {"app_name": "NeroNet", "app_version": "2.3.3", "protocol_version": "v11"}
    )
    return resolve_provider(info).provider


def test_real_neronet_identity(provider):
    assert provider.id == "neronet"
    assert provider.contract_version == "2.3.3"
    for version, protocol in [("2.3.2", "v11"), ("2.3.4", "v11"), ("2.3.3", "v12")]:
        with pytest.raises(QQToolError):
            resolve_provider(VersionInfo("NeroNet", version, protocol))


@pytest.mark.parametrize("operation,params,expected", [
    ("qq_group_history.list", {"group_id": 30001}, {"group_id": 30001, "count": 20}),
    ("qq_friend_history.list", {"user_id": 20001, "message_seq": 42}, {"user_id": 20001, "message_seq": 42, "count": 20}),
    ("qq_group_history.list", {"group_id": 30001, "message_id": 123}, {"group_id": 30001, "message_id": 123, "count": 20}),
    ("qq_forward_get.get", {"res_id": "opaque-forward", "depth": 2}, {"id": "opaque-forward"}),
    ("qq_forward_get.get", {"message_id": 123, "depth": 1}, {"message_id": 123}),
    ("qq_private_files.url", {"user_id": 20001, "file_id": "f", "file_hash": "h"}, {"file_id": "f", "file_hash": "h"}),
    ("qq_message_manage.reaction_remove", {"message_id": 123, "emoji_id": "76"}, {"message_id": 123, "emoji_id": "76", "set": False}),
    ("qq_friend_request.approve", {"flag": "example", "remark": "test"}, {"flag": "example", "remark": "test", "approve": True}),
])
def test_action_parameter_contract(provider, operation, params, expected):
    spec = OPERATION_MAP[operation]
    assert provider.prepare_action(spec, params, page_size=20) == (spec.action, expected)


def test_capabilities_do_not_claim_missing_or_unverified_operations(provider):
    for operation in ("qq_friend_list.unidirectional", "qq_recent_contacts.list", "qq_group_request.ignored"):
        assert not provider.capability(OPERATION_MAP[operation]).supported
    assert provider.capability(OPERATION_MAP["qq_group_members.detail"]).supported
    assert provider.capability(OPERATION_MAP["qq_send_message.send"]).supported
    assert not provider.capability(replace(OPERATION_MAP["qq_status.login"], action="get_credentials")).supported


@pytest.mark.parametrize("operation,params", [
    ("qq_account_manage.set_profile", {"company": "x"}),
    ("qq_group_member_manage.title", {"duration": 60}),
    ("qq_notice.send", {"title": "x"}),
    ("qq_group_manage.leave", {"is_dismiss": True}),
    ("qq_group_history.list", {"message_id": 1, "message_seq": 2}),
    ("qq_media.ocr", {"path": "file.png"}),
    ("qq_send_message.send", {"components": [{"type": "contact"}], "target": {"type": "current"}}),
    ("qq_send_message.send", {"components": [{"type": "location"}], "target": {"type": "current"}}),
])
def test_incompatible_parameters_fail_before_transport(provider, operation, params):
    with pytest.raises(QQToolError):
        provider.validate_parameters(OPERATION_MAP[operation], params)


def test_available_actions_intersection_has_no_permission_escalation(provider):
    limited = provider.restrict_actions(["get_version_info", "get_status", "send_group_msg", "send_private_msg", "get_credentials"])
    assert limited.capability(OPERATION_MAP["qq_status.runtime"]).supported
    assert limited.capability(OPERATION_MAP["qq_send_message.send"]).supported
    assert not limited.capability(OPERATION_MAP["qq_group_members.detail"]).supported
    assert not limited.capability(OPERATION_MAP["qq_group_member_manage.kick"]).supported
    assert "get_credentials" not in limited.actions
    assert provider.capability(OPERATION_MAP["qq_group_members.detail"]).supported
    with pytest.raises(QQToolError):
        provider.restrict_actions({"actions": ["get_status"]})


def test_media_does_not_claim_local_files(provider):
    spec = OPERATION_MAP["qq_media.get_image"]
    assert provider.local_media(spec, {"file": "/etc/shadow"}) is None
    assert provider.media_input(OPERATION_MAP["qq_media.ocr"]) == "remote_image"


def test_all_operations_have_explicit_support_or_reason(provider):
    for spec in OPERATIONS:
        cap = provider.capability(spec)
        assert cap.supported or cap.reason

def test_first_deploy_profile_keeps_group_wake_and_disables_risky_apis():
    import json
    from pathlib import Path
    from astrbot_plugin_qq_enhance.runtime import validate_config
    from astrbot_plugin_qq_enhance.capabilities import operation_availability

    profile = Path(__file__).parents[1] / "docs" / "neronet-safe-profile.json"
    config = validate_config(json.loads(profile.read_text(encoding="utf-8")))
    assert not any(config["permissions"].values())
    assert not config["debounce"]["inherit_group_wake"]
    assert not config["debounce"]["enabled"]
    assert config["notice_events"]["notify/poke"]["mode"] != "respond"
    assert not config["interaction_response"]["respond_to_red_packet"]
    assert not config["network"]["allow_private_network"]
    assert not config["request_notifications"]["enabled"]
    assert not operation_availability(config, OPERATION_MAP["qq_group_member_manage.kick"]).configured
    assert not operation_availability(config, OPERATION_MAP["qq_message_manage.recall"]).configured
    assert operation_availability(config, OPERATION_MAP["qq_message_manage.reaction_add"]).configured
