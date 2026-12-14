"""Repair settings (data-model.md settings.repair.max_page_change, view.show_corrections, view.show_original)."""

import pytest


def test_defaults(app_client):
    s = app_client.get("/api/settings").json()
    assert s["repair.max_page_change"] == 0.15
    assert s["view.show_corrections"] is True
    assert s["view.show_original"] is False


def test_patch_and_persist(app_client):
    r = app_client.patch("/api/settings", json={"repair.max_page_change": 0.25, "view.show_original": True,
                                                "view.show_corrections": False})
    assert r.status_code == 200
    s = app_client.get("/api/settings").json()
    assert s["repair.max_page_change"] == 0.25 and s["view.show_original"] is True
    assert s["view.show_corrections"] is False


@pytest.mark.parametrize("value", [0.04, 0.41, -1, 5])
def test_max_page_change_range_is_enforced(app_client, value):
    r = app_client.patch("/api/settings", json={"repair.max_page_change": value})
    assert r.status_code == 422
    assert app_client.get("/api/settings").json()["repair.max_page_change"] == 0.15


@pytest.mark.parametrize("value", [0.05, 0.40])
def test_range_boundaries_are_accepted(app_client, value):
    assert app_client.patch("/api/settings", json={"repair.max_page_change": value}).status_code == 200
