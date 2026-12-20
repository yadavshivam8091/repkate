"""Package scaffold smoke tests."""


def test_package_exposes_run_facade() -> None:
    import repkate_agent_browser

    assert "run_recipe" in repkate_agent_browser.__all__
    assert callable(repkate_agent_browser.run_recipe)
