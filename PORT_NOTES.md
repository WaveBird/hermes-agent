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
