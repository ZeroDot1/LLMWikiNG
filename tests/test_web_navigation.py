def test_authenticated_html_navigation_skips_recursive_wiki_stats(
    client, auth_cookie, monkeypatch
):
    import core.config as config

    def unexpected_stats_scan(*args, **kwargs):
        raise AssertionError("sidebar metadata must not trigger recursive wiki stats")

    monkeypatch.setattr(config, "_get_wiki_stats", unexpected_stats_scan)
    client.cookies.update(auth_cookie)

    response = client.get("/LLMWikiNG/graph")

    assert response.status_code == 200
