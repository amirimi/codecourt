"""The plugin options of a revision's own `addopts`, read from the configuration file pytest itself would use."""

from curator.domain.pytest_options import plugin_options


def test_plugins_are_read_from_the_pyproject_table_as_a_string_or_a_list():
    assert plugin_options({"pyproject.toml": '[tool.pytest.ini_options]\naddopts = "-rfEX -p pytester --strict-markers"\n'}) == ("pytester",)
    assert plugin_options({"pyproject.toml": '[tool.pytest.ini_options]\naddopts = ["-rfEX", "-p", "pytester"]\n'}) == ("pytester",)
    assert plugin_options({"pyproject.toml": '[tool.pytest]\naddopts = ["-p", "pytester"]\n'}) == ("pytester",)


def test_plugins_are_read_from_each_ini_file():
    assert plugin_options({"pytest.ini": "[pytest]\naddopts =\n  # a comment\n  --cov=aiohttp\n  -p no:aiohttp\n"}) == ("no:aiohttp",)
    assert plugin_options({"tox.ini": "[tox]\nenvlist = py\n[pytest]\naddopts = -ra -p pytester\n"}) == ("pytester",)
    assert plugin_options({"setup.cfg": "[tool:pytest]\naddopts = -ppytester -p no:cacheprovider\n"}) == ("pytester", "no:cacheprovider")


def test_the_first_file_that_configures_pytest_decides_alone():
    files = {"pytest.ini": "[pytest]\naddopts = -ra\n", "setup.cfg": "[tool:pytest]\naddopts = -p pytester\n"}
    assert plugin_options(files) == ()
    files = {"pyproject.toml": "[project]\nname = 'x'\n", "setup.cfg": "[tool:pytest]\naddopts = -p pytester\n"}
    assert plugin_options(files) == ("pytester",)


def test_files_without_readable_options_give_no_plugins():
    assert plugin_options({}) == ()
    assert plugin_options({"pyproject.toml": "not toml ["}) == ()
    assert plugin_options({"tox.ini": "no section\n"}) == ()
    assert plugin_options({"pytest.ini": "[pytest]\naddopts = -p 'unclosed\n"}) == ()
    assert plugin_options({"pytest.ini": "[pytest]\naddopts = -ra -p\n"}) == ()
