"""Regression checks for the updater/container restart handoff."""


def test_container_update_uses_supervisor_without_second_signal(monkeypatch):
    import api.routes.pages as pages

    signals = []
    monkeypatch.setattr(pages, "_is_containerized_runtime", lambda: True)
    monkeypatch.setattr(pages, "_trigger_server_restart", lambda: signals.append("signal"))

    pages._schedule_update_restart()

    assert signals == []


def test_host_update_still_schedules_server_restart(monkeypatch):
    import api.routes.pages as pages

    signals = []
    monkeypatch.setattr(pages, "_is_containerized_runtime", lambda: False)
    monkeypatch.setattr(pages, "_trigger_server_restart", lambda: signals.append("signal"))

    pages._schedule_update_restart()

    assert signals == ["signal"]
