# Fork port: upstream 2026-12-07 + our features

Base: `NousResearch/hermes-agent@ada538d862a48f6cf74201d1186abddfcdacdbf9` (2026-12-07).

This branch ports the fork's own features onto the current upstream tree, where
Feishu/Lark has left core and lives in the official plugin
(`NousResearch/hermes-official-plugins/feishu`).

## What is here

1. `plugins/platforms/feishu/` — the official Feishu plugin (2.0.0, fetched from
   hermes-official-plugins HEAD 2026-12-06) vendored back into the fork, plus our
   patches:
   - **CardKit v1 streaming cards** (`send_streaming_card`,
     `_update_streaming_card_content`, `stop_streaming_card`,
     `_build_streaming_card_json`, `streaming_cards_enabled`); `send()` uses a card
     when `metadata.expect_edits` is set, `edit_message()` routes to CardKit and
     honors `finalize=True`. Falls back to text whenever CardKit/lark-oapi is absent.
   - **>25MB inbound file download**: Range-chunked fallback
     (`_download_feishu_resource_chunked`) when Feishu returns code 234037.
   - **`feishu_doc_read`**: accepts a doc token, a docx URL, or a wiki URL (resolved
     via `/open-apis/wiki/v2/spaces/get_node`).
   - **`feishu_drive_search_docs`**: document search via
     `/open-apis/search/v2/doc_wiki/search` (5th drive tool).
   - **Module-level lark client fallback** (`lark_client.set_module_client`) so the
     doc/drive tools also work in the main gateway agent, not only inside comment
     runs; the adapter sets/clears it on connect/disconnect.
   - `register.py`: upstream's `core_ships_feishu()` staged-migration guard is
     bypassed — the plugin is vendored into the fork, so the guard would detect
     itself and stay inactive.

2. `plugins/hermes-ssh/` — unchanged port; 4 tools (`ssh_exec`, `ssh_status`,
   `ssh_connect`, `ssh_disconnect`), audit log and Feishu receipt card. `Platform`
   lookups still work on the new core (dynamic `Platform("feishu")`).

3. `plugins/cc-bridge/` — Feishu-topic ↔ Claude Code bridge. Adapted to the new
   core: `Platform.FEISHU` is gone, so adapter lookup uses `Platform("feishu")`
   with a value-based fallback; the legacy `gateway.platforms.feishu.adapter`
   import now falls back to `hermes_plugins.feishu.adapter` /
   `plugins.platforms.feishu.adapter`. Uses `adapter._feishu_send_with_retry`,
   `_finalize_send_result`, `_add_reaction`, `_remove_reaction`,
   `send_streaming_card` and `_client` — all present on the official adapter
   (plus our CardKit methods).

## Verification

`verify_port.py` (in the task workspace) against this tree:

- CardKit card JSON 2.0 + streaming element id
- CardKit methods present; `send()`/`edit_message()` route through CardKit
- chunked Range download fallback present
- module-level client fallback
- doc tool URL/token parsing (wiki/docx/obj_token)
- drive search tool registered
- feishu plugin `register()` → platform `feishu` + 6 tools
- cc-bridge import + `register()`
- hermes-ssh import + `register()` → 4 tools

All probes pass.

## Round 2: remaining fork-only core tweaks (also ported)

4. `gateway/stream_consumer.py`: `_uses_streaming_card` — while an adapter renders
   edits as a CardKit streaming card, never split on overflow and never append the
   block cursor (a split would kill the live card and start a new one per chunk).
5. Approval `tool_tag` chain: `approval/gate.py` (`check_all_command_guards(...,
   tool_tag=...)` → `_ask_human` → gateway payload), `gateway/platforms/base.py`
   (`ExecApprovalPrompt.source_tag`, `send_exec_approval(source_tag=...)`),
   `gateway/run_turn_runner.py` (prefixes the description and forwards `source_tag`).
   This is what lets `hermes-ssh` call `check_all_command_guards(..., tool_tag="SSH·gz")`
   without a `TypeError`, and shows `[SSH·gz]` in the approval card.
6. `agent/display.py`: `build_tool_preview` renders ssh tools as `[target] command`.
7. `tools/mcp/models.py`: `_PARKED_RETRY_INTERVAL` 300 → 5 seconds.
8. `tools/deferral.py`: `_recover_name_from_arguments` lifts a tool name folded into
   `arguments` (or nested `arguments` layers) back to the entry level before schema
   validation.

9. `plugins/platforms/yuanbao/` — the Hermes Labs Yuanbao plugin (2.0.1) vendored
   back into the fork, with the fork's COS upload patch: standard regional endpoint
   (`{bucket}.cos.{region}.myqcloud.com` instead of the accelerate domain), 100 MB
   cap (was 50), and 3 retries with backoff on `RemoteProtocolError`/`ConnectError`.
   Its `core_ships_yuanbao()` staged guard is bypassed for the same reason as Feishu.

Deliberately NOT ported: `hermes_cli/web_routers/sessions.py` bulk-delete rewrite
(upstream now ships the newer owner-handoff implementation); `web/**` (the `web/`
tree no longer exists upstream — apps/desktop replaced it); `toolsets.py` /
`acp_adapter/tools.py` feishu search registration (plugin tool registration covers it).
