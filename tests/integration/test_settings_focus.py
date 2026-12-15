"""Focus view and context settings (specs/004 data-model "Settings", T007)."""


def test_defaults(app_client):
    s = app_client.get("/api/settings").json()
    assert s["reader_layout"] == "focus"
    assert (s["focus.dim_sentence"], s["focus.dim_paragraph"], s["focus.open_levels"]) == (0.55, 0.3, [])
    assert s["overlays"]["notes"] is True
    assert (s["context.auto_limit_usd"], s["context.prefetch"]) == (0, False)


def test_patch_and_ranges(app_client):
    for bad in ({"reader_layout": "grid"}, {"focus.dim_sentence": 0.1}, {"focus.dim_paragraph": 1.5},
                {"focus.open_levels": ["chapter"]}, {"context.auto_limit_usd": 2}):
        assert app_client.patch("/api/settings", json=bad).status_code == 422, bad
    r = app_client.patch("/api/settings", json={
        "reader_layout": "side_by_side", "focus.dim_sentence": 0.7, "focus.dim_paragraph": 0.1,
        "focus.open_levels": ["paragraph", "section"], "overlays": {"notes": False},
        "context.auto_limit_usd": 0.02, "context.prefetch": True})
    assert r.status_code == 200, r.text
    s = app_client.get("/api/settings").json()
    assert s["reader_layout"] == "side_by_side" and s["focus.open_levels"] == ["paragraph", "section"]
    assert s["overlays"]["notes"] is False and s["context.prefetch"] is True


def test_prefetch_needs_a_limit(app_client):
    assert app_client.patch("/api/settings", json={"context.prefetch": True}).status_code == 422
    assert app_client.patch("/api/settings", json={"context.auto_limit_usd": 0.01,
                                                   "context.prefetch": True}).status_code == 200
    # Taking the limit away turns prefetch off rather than refusing.
    r = app_client.patch("/api/settings", json={"context.auto_limit_usd": 0})
    assert r.status_code == 200 and r.json()["context.prefetch"] is False
