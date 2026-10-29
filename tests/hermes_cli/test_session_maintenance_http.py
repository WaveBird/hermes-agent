"""Legacy bulk maintenance must exclude the real gateway owner reservation."""
import httpx
import pytest
from fastapi import FastAPI

from gateway.runtime_ownership import ProfileOwnership
from hermes_cli.web_routers.sessions import manage_router
from hermes_state import SessionDB


@pytest.mark.asyncio
async def test_maintenance_routes_refuse_live_owner_without_changing_rows(tmp_path, monkeypatch):
    monkeypatch.setattr('hermes_state._default_db_path', lambda: tmp_path / 'state.db')
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    app = FastAPI()
    app.include_router(manage_router)
    with SessionDB(db_path=tmp_path / 'state.db') as db:
        db.create_session('ended-empty', source='cli')
        db.end_session('ended-empty', 'complete')
        before = db.get_session('ended-empty')
        owner = ProfileOwnership()
        owner.reserve([tmp_path])
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost') as client:
                # bulk-delete is no longer store maintenance: it fans out over the owner's
                # per-session delete verb (see the forwarding test below), so only the
                # single-transaction maintenance actions can still be refused this way.
                for method, path, body in [('DELETE', 'empty', None),
                        ('POST', 'owner-backfill', {}),
                        ('POST', 'prune', {'older_than_days': 1})]:
                    response = await client.request(method, '/api/sessions/' + path, json=body)
                    assert response.status_code == 409, (path, response.text)
                    assert 'maintenance' in response.json()['detail'].lower()
                    assert db.get_session('ended-empty') == before
        finally:
            owner.close()


@pytest.mark.asyncio
async def test_owner_less_bulk_delete_still_deletes_through_the_receipt_path(tmp_path, monkeypatch):
    """With no gateway owning the store, each row still takes the canonical delete
    receipt (the offline store path), keeping the old bulk semantics: absent ids are
    skipped, children are orphaned, and the count is the selected rows."""
    monkeypatch.setattr('hermes_state._default_db_path', lambda: tmp_path / 'state.db')
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    from hermes_cli import web_server
    monkeypatch.setattr(web_server, '_has_valid_session_token', lambda req: True)
    app = FastAPI()
    app.include_router(manage_router)
    with SessionDB(db_path=tmp_path / 'state.db') as db:
        db.create_session('parent', source='cli')
        db.create_session('child', source='cli', parent_session_id='parent')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost') as client:
            result = await client.post('/api/sessions/bulk-delete', json={'ids': ['parent', 'absent']})
            assert result.status_code == 200, result.text
            assert result.json() == {'ok': True, 'deleted': 1, 'skipped_active': []}
            assert db.get_session('parent') is None
            assert db.get_session('child')['parent_session_id'] is None


@pytest.mark.asyncio
async def test_bulk_delete_forwards_one_owner_receipt_per_row(tmp_path, monkeypatch):
    """The reported failure: a live gateway owns the store, so a store-level bulk write
    could only 409 and every hand-picked delete died. The endpoint must fan out over the
    owner's per-session delete verb instead — one fenced receipt per row — and report a
    refused row on its own rather than failing the whole selection."""
    import hermes_cli.web_server_sessions as web_sessions
    from hermes_cli.gateway_client import GatewayRPCError

    monkeypatch.setattr('hermes_state._default_db_path', lambda: tmp_path / 'state.db')
    monkeypatch.setenv('HERMES_HOME', str(tmp_path))
    from hermes_cli import web_server
    monkeypatch.setattr(web_server, '_has_valid_session_token', lambda req: True)
    app = FastAPI()
    app.include_router(manage_router)
    calls = []

    async def fake_owner(profile, actor, params):
        calls.append(dict(params))
        if params['session_id'] == 'busy':
            raise GatewayRPCError('session_busy')
        if params['session_id'] == 'broken':
            raise GatewayRPCError('storage_unavailable')
        return {'session_id': params['session_id'], 'deleted_ids': [params['session_id']]}

    monkeypatch.setattr(web_sessions, '_mutate_via_gateway_owner', fake_owner)
    with SessionDB(db_path=tmp_path / 'state.db') as db:
        for sid in ('gone-1', 'gone-2', 'busy', 'broken'):
            db.create_session(sid, source='cli')
        revisions = {sid: db.get_session(sid)['runtime_revision']
                     for sid in ('gone-1', 'gone-2', 'busy', 'broken')}
        generations = {sid: db.get_session(sid)['runtime_generation']
                       for sid in ('gone-1', 'gone-2', 'busy', 'broken')}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost') as client:
            result = await client.post(
                '/api/sessions/bulk-delete',
                json={'ids': ['gone-1', 'gone-2', 'busy', 'broken', 'absent']})
        assert result.status_code == 200, result.text
        assert result.json() == {
            'ok': False, 'deleted': 2, 'skipped_active': ['busy'],
            'failed': [{'id': 'broken', 'reason': 'storage_unavailable'}]}
        # Existing rows only, in request order; an absent id is never forwarded.
        assert [c['session_id'] for c in calls] == ['gone-1', 'gone-2', 'busy', 'broken']
        assert all(c['operation'] == 'delete' and c['payload'] == {} for c in calls)
        assert {c['session_id']: c['expected_revision'] for c in calls} == revisions
        # Deleting is fenced on the generation too, as the single-row DELETE is.
        assert {c['session_id']: c['expected_generation'] for c in calls} == generations
        # One receipt identity per row, so a retry of one row is not the other row's.
        assert len({c['request_id'] for c in calls}) == len(calls)
        # The owner wrote (or refused); this process must not have deleted anything itself.
        assert db.get_session('gone-1') is not None
