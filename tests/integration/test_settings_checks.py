"""Check settings (specs/003 data-model "Settings")."""


def test_defaults(app_client):
    s = app_client.get("/api/settings").json()
    assert s["checks_overlap_threshold"] == 0.70
    assert s["overlays"]["glosses"] is True and s["overlays"]["flags"] is True


def test_patch_range_and_use(app_client, app):
    from philreader.db.repo import settings as settings_repo

    for bad in (0.1, 0.99):
        assert app_client.patch("/api/settings", json={"checks_overlap_threshold": bad}).status_code == 422
    r = app_client.patch("/api/settings", json={"checks_overlap_threshold": 0.4,
                                                "overlays": {"glosses": False, "flags": False}})
    assert r.status_code == 200
    s = app_client.get("/api/settings").json()
    assert s["checks_overlap_threshold"] == 0.4 and s["overlays"]["glosses"] is False
    assert s["overlays"]["flags"] is False and s["overlays"]["terms"] is True
    assert settings_repo.overlap_threshold(app.state.pr.db) == 0.4
