"""The static reading of a revision's dependency inputs and the interpreter chosen for it. Nothing here runs upstream
code: setup.py is read by AST."""

from datetime import date

from curator.domain.dependencies import Interpreter, Unresolved, environment_spec, generated_version_files, included_paths, pinned_version, project_inputs, requirement_includes


INTERPRETERS = (
    Interpreter(version="3.8.20", released=date(2019, 10, 14)),
    Interpreter(version="3.9.25", released=date(2020, 10, 5)),
    Interpreter(version="3.10.22", released=date(2021, 10, 4)),
    Interpreter(version="3.11.18", released=date(2022, 10, 24)),
    Interpreter(version="3.12.16", released=date(2023, 10, 2)),
)

SETUP_PY_2018 = '''
import os
from setuptools import setup

requires = [
    'chardet>=3.0.2,<3.1.0',
    'idna>=2.5,<2.8',
]
test_requirements = ['pytest-httpbin==0.0.7', 'pytest-mock', 'pytest>=2.8.0']

setup(
    name='requests',
    install_requires=requires,
    tests_require=test_requirements,
    extras_require={'security': ['pyOpenSSL >= 0.14'], 'socks': ['PySocks>=1.5.6, !=1.5.7']},
    python_requires=">=2.7, !=3.0.*, !=3.1.*, !=3.2.*, !=3.3.*",
)
'''

PYPROJECT = '''
[project]
name = "Click"
requires-python = ">=3.10"
dependencies = ["colorama; platform_system == 'Windows'"]

[project.optional-dependencies]
docs = ["sphinx"]

[dependency-groups]
tests = ["pytest", {include-group = "typing"}]
typing = ["mypy"]
'''

SETUP_CFG = '''
[metadata]
name = attrs

[options]
python_requires = >=3.6
install_requires =

[options.extras_require]
tests =
    hypothesis
    pytest>=4.3.0
docs = sphinx
'''


def test_setup_py_gives_runtime_and_tests_require_by_ast():
    found = project_inputs({"setup.py": SETUP_PY_2018}, (), (), "fallback")
    assert found.name == "requests"
    assert found.requirements == ("chardet<3.1.0,>=3.0.2", "idna<2.8,>=2.5", "pytest-httpbin==0.0.7", "pytest-mock", "pytest>=2.8.0")
    assert found.requires_python == ">=2.7, !=3.0.*, !=3.1.*, !=3.2.*, !=3.3.*"


def test_pyproject_takes_the_tests_group_with_its_includes_and_not_docs():
    found = project_inputs({"pyproject.toml": PYPROJECT}, (), (), "fallback")
    assert found.name == "Click"
    assert found.requirements == ('colorama; platform_system == "Windows"', "mypy", "pytest")
    assert found.requires_python == ">=3.10"


def test_setup_cfg_takes_the_tests_extra():
    found = project_inputs({"setup.cfg": SETUP_CFG}, (), (), "fallback")
    assert found.requirements == ("hypothesis", "pytest>=4.3.0")
    assert found.requires_python == ">=3.6"


def test_requirement_files_win_over_extras_and_expand_the_project_itself():
    files = {
        "setup.py": SETUP_PY_2018,
        "requirements-dev.txt": "# tools\n-e .[socks]\n-r requirements/base.txt\npytest-cov  # coverage\n--index-url https://example.invalid\ngit+https://example.invalid/x.git\n",
        "requirements/base.txt": "requests==2.0\nmock\n",
    }
    found = project_inputs(files, (), (), "fallback")
    assert found.requirements == ("PySocks!=1.5.7,>=1.5.6", "chardet<3.1.0,>=3.0.2", "idna<2.8,>=2.5", "mock", "pytest-cov")
    assert found.dropped == ("git+https://example.invalid/x.git",)


def test_a_profile_named_file_is_read_and_the_defaults_are_not():
    files = {"setup.py": SETUP_PY_2018, "requirements-dev.txt": "nose\n", "ci/test.txt": "hypothesis\n"}
    found = project_inputs(files, ("ci/test.txt",), (), "fallback")
    assert "hypothesis" in found.requirements
    assert "nose" not in found.requirements


def test_the_interpreter_is_the_newest_released_ninety_days_before_and_admitted():
    found = environment_spec(project_inputs({"pyproject.toml": PYPROJECT}, (), (), "fallback"), date(2023, 12, 1), INTERPRETERS, "src")
    assert not isinstance(found, Unresolved)
    assert found.python == "3.11.18"
    assert found.exclude_newer == date(2023, 12, 1)
    assert found.requirements[-1] == "pytest"
    assert found.source_root == "src"


def test_an_old_revision_runs_on_the_oldest_interpreter_with_dependencies_six_months_after_it():
    found = environment_spec(project_inputs({"setup.py": SETUP_PY_2018}, (), (), "fallback"), date(2018, 10, 29), INTERPRETERS, "")
    assert not isinstance(found, Unresolved)
    assert found.python == "3.8.20"
    assert found.exclude_newer == date(2020, 4, 11)
    assert found.project == "requests"


def test_a_revision_that_excludes_every_interpreter_is_unresolved():
    found = environment_spec(project_inputs({"setup.py": "from setuptools import setup\nsetup(name='x', python_requires='<3')\n"}, (), (), "fallback"), date(2020, 1, 1), INTERPRETERS, "")
    assert isinstance(found, Unresolved)


def test_the_spec_id_follows_its_content():
    inputs = project_inputs({"setup.py": SETUP_PY_2018}, (), (), "fallback")
    first = environment_spec(inputs, date(2021, 1, 1), INTERPRETERS, "")
    second = environment_spec(inputs, date(2021, 1, 1), INTERPRETERS, "")
    third = environment_spec(inputs, date(2021, 1, 2), INTERPRETERS, "")
    assert not isinstance(first, Unresolved) and not isinstance(second, Unresolved) and not isinstance(third, Unresolved)
    assert first.id == second.id != third.id


def test_a_name_that_is_not_a_literal_falls_back_to_the_repository_name():
    found = project_inputs({"setup.py": "from setuptools import setup\nsetup(name=about['title'], install_requires=['requests>=1', 'idna'])\n"}, (), (), "requests")
    assert found.name == "requests"
    assert found.requirements == ("idna",)


def test_included_paths_are_relative_to_the_including_file():
    assert included_paths("requirements/dev.txt", "-r base.txt\n--requirement=../extra.txt\npytest\n") == ("requirements/base.txt", "extra.txt")


SETUP_PY_COMPUTED = '''
from setuptools import setup

EXTRAS_REQUIRE = {
    "docs": ["sphinx"],
    "tests-no-zope": ["coverage", "hypothesis", "pytest>=4.3.0"],
}
EXTRAS_REQUIRE["tests"] = EXTRAS_REQUIRE["tests-no-zope"] + ["zope.interface"]
EXTRAS_REQUIRE["dev"] = EXTRAS_REQUIRE["tests"] + EXTRAS_REQUIRE["docs"] + ["pre-commit"]

setup(name="attrs", extras_require=EXTRAS_REQUIRE, python_requires=">=2.7")
'''

TOX_INI = '''
[tox]
envlist = py38

[testenv]
extras = tests
deps =
    pretend
    {[base]deps}
    -r requirements/extra.txt
commands = pytest
'''

NOXFILE = '''
import nox

@nox.session(python=["3.8", "3.9"])
def tests(session):
    session.install("coverage<5.0.0", "pretend", "pytest>=4.4.0")
    session.install(".")

@nox.session
def lint(session):
    session.install("flake8")
'''


def test_setup_py_extras_built_from_other_values_are_evaluated():
    found = project_inputs({"setup.py": SETUP_PY_COMPUTED}, (), (), "attrs")
    assert found.requirements == ("coverage", "hypothesis", "pytest>=4.3.0", "zope.interface")


def test_tox_testenv_deps_and_extras_are_read_after_the_requirement_files():
    files = {"setup.py": SETUP_PY_COMPUTED, "tox.ini": TOX_INI, "requirements/extra.txt": "simplejson\n"}
    found = project_inputs(files, (), (), "attrs")
    assert found.requirements == ("coverage", "hypothesis", "pretend", "pytest>=4.3.0", "simplejson", "zope.interface")


def test_the_noxfile_test_sessions_installs_are_read_and_lint_is_not():
    found = project_inputs({"noxfile.py": NOXFILE, "setup.py": "from setuptools import setup\nsetup(name='packaging')\n"}, (), (), "packaging")
    assert found.requirements == ("coverage<5.0.0", "pretend", "pytest>=4.4.0")


def test_tox_and_noxfile_includes_are_found_for_fetching():
    assert requirement_includes("tox.ini", TOX_INI) == ("requirements/extra.txt",)
    assert requirement_includes("noxfile.py", 'def tests(session):\n    session.install("-r", "tests/requirements.txt")\n') == ("tests/requirements.txt",)


def test_tox_factor_conditions_keep_only_the_test_values():
    tox = "[testenv]\nextras =\n    tests: tests\n    mypy: tests-mypy\ndeps =\n    py38-tests: pretend\n    docs: sphinx\n    coverage\n"
    files = {"tox.ini": tox, "pyproject.toml": '[project]\nname = "attrs"\n[project.optional-dependencies]\ntests = ["hypothesis"]\ntests-mypy = ["mypy"]\n'}
    found = project_inputs(files, (), (), "attrs")
    assert found.requirements == ("coverage", "hypothesis", "pretend")


def test_a_tox_environment_substitution_takes_its_default():
    files = {"tox.ini": "[testenv]\nextras = {env:TOX_AP_TEST_EXTRAS:tests}\n", "setup.py": "from setuptools import setup\nsetup(name='attrs', extras_require={'tests': ['hypothesis']})\n"}
    assert project_inputs(files, (), (), "attrs").requirements == ("hypothesis",)


HTTPX_2019_REQUIREMENTS = """-e .

# Optional
brotlipy==0.7.*

black --no-binary=regex
pytest
pytest-asyncio
trustme
uvicorn
"""


def test_a_root_requirements_file_that_names_pytest_gives_the_test_requirements():
    files = {"setup.py": "from setuptools import setup\nsetup(name='httpx', install_requires=['h11'])\n", "requirements.txt": HTTPX_2019_REQUIREMENTS}
    found = project_inputs(files, (), (), "httpx")
    assert {"trustme", "uvicorn", "pytest", "pytest-asyncio", "h11"} <= set(found.requirements)


def test_a_root_requirements_file_without_pytest_is_no_test_source():
    files = {"setup.py": SETUP_PY_2018, "requirements.txt": "certifi\nidna\n"}
    found = project_inputs(files, (), (), "requests")
    assert "certifi" not in found.requirements
    assert "pytest-mock" in found.requirements


def test_a_conventional_file_wins_over_the_root_requirements_file():
    files = {"setup.py": SETUP_PY_2018, "requirements-dev.txt": "nose\n", "requirements.txt": "pytest\ntrustme\n"}
    found = project_inputs(files, (), (), "requests")
    assert "nose" in found.requirements
    assert "trustme" not in found.requirements


ANYIO_PYPROJECT = '''
[project]
name = "anyio"
dependencies = ["idna>=2.8", "sniffio>=1.1"]

[project.entry-points]
pytest11 = {anyio = "anyio.pytest_plugin"}
console_scripts = {anyio = "anyio.cli:main"}
'''

ANYIO_SETUP_CFG = '''
[metadata]
name = anyio

[options.entry_points]
pytest11 =
    anyio = anyio.pytest_plugin
'''

ANYIO_SETUP_PY = """
from setuptools import setup
setup(name='anyio', entry_points={'pytest11': ['anyio = anyio.pytest_plugin']})
"""


def test_the_project_s_own_pytest_plugin_is_read_from_each_metadata_file():
    for name, text in (("pyproject.toml", ANYIO_PYPROJECT), ("setup.cfg", ANYIO_SETUP_CFG), ("setup.py", ANYIO_SETUP_PY)):
        assert project_inputs({name: text}, (), (), "anyio").plugins == ("anyio = anyio.pytest_plugin",), name


def test_the_spec_carries_the_plugins_and_its_id_follows_them():
    inputs = project_inputs({"pyproject.toml": ANYIO_PYPROJECT}, (), (), "anyio")
    without = project_inputs({"pyproject.toml": ANYIO_PYPROJECT.split("[project.entry-points]")[0]}, (), (), "anyio")
    spec = environment_spec(inputs, date(2024, 6, 1), INTERPRETERS, "src")
    other = environment_spec(without, date(2024, 6, 1), INTERPRETERS, "src")
    assert not isinstance(spec, Unresolved) and not isinstance(other, Unresolved)
    assert spec.plugins == ("anyio = anyio.pytest_plugin",) and other.plugins == ()
    assert spec.id != other.id


ANYIO_WITH_SELF_EXTRA = '''
[project]
name = "anyio"
dependencies = ["idna>=2.8"]

[project.optional-dependencies]
trio = ["trio >= 0.32.0"]
doc = ["sphinx"]

[dependency-groups]
test = ["anyio[trio]", "pytest >= 7.0"]
'''


def test_a_test_requirement_naming_the_project_with_extras_installs_those_extras():
    found = project_inputs({"pyproject.toml": ANYIO_WITH_SELF_EXTRA}, (), (), "anyio")
    assert "trio>=0.32.0" in found.requirements
    assert "sphinx" not in found.requirements


def test_the_extras_a_profile_names_join_the_test_requirements():
    files = {"pyproject.toml": ANYIO_WITH_SELF_EXTRA.replace('"anyio[trio]", ', "")}
    assert "trio>=0.32.0" not in project_inputs(files, (), (), "anyio").requirements
    assert "trio>=0.32.0" in project_inputs(files, (), ("trio",), "anyio").requirements


def test_the_version_files_a_build_backend_generates_are_read_from_pyproject():
    assert generated_version_files({"pyproject.toml": '[tool.hatch.build.hooks.vcs]\nversion-file = "src/urllib3/_version.py"\n'}) == ("src/urllib3/_version.py",)
    assert generated_version_files({"pyproject.toml": '[tool.setuptools_scm]\nwrite_to = "src/attr/_version.py"\n'}) == ("src/attr/_version.py",)
    assert generated_version_files({"pyproject.toml": '[tool.setuptools_scm]\nversion_file = "pkg/_v.py"\n'}) == ("pkg/_v.py",)
    assert generated_version_files({"pyproject.toml": "[project]\nname = 'x'\n"}) == ()
    assert generated_version_files({"pyproject.toml": "not toml ["}) == ()


def test_a_marked_self_reference_keeps_its_marker_on_the_extra_it_expands():
    files = {"pyproject.toml": ANYIO_WITH_SELF_EXTRA.replace('"anyio[trio]"', "\"anyio[trio]; python_version < '3'\"")}
    tests = project_inputs(files, (), (), "anyio").tests
    assert 'trio>=0.32.0; python_version < "3"' in tests
    assert "trio>=0.32.0" not in tests


def test_an_unrelated_hatch_value_finds_no_version_file():
    assert generated_version_files({"pyproject.toml": '[tool]\nhatch = "unrelated"\n'}) == ()
    assert generated_version_files({"pyproject.toml": '[tool.hatch]\nbuild = "x"\n'}) == ()


def test_a_file_a_root_requirements_file_includes_from_elsewhere_is_no_conventional_test_file():
    files = {"setup.py": SETUP_PY_COMPUTED, "tox.ini": TOX_INI, "requirements.txt": "-r other/requirements/test-data.txt\n", "other/requirements/test-data.txt": "nose\n"}
    found = project_inputs(files, (), (), "attrs")
    assert "nose" not in found.requirements
    assert "pretend" in found.requirements


PYTEST_SETUP_PY = """from setuptools import setup


def main():
    setup(use_scm_version={"write_to": "src/_pytest/_version.py"}, package_dir={"": "src"})


if __name__ == "__main__":
    main()
"""


def test_the_version_file_a_setup_script_names_for_setuptools_scm_is_read_by_its_syntax():
    assert generated_version_files({"setup.py": PYTEST_SETUP_PY}) == ("src/_pytest/_version.py",)
    assert generated_version_files({"setup.py": "from setuptools import setup\nsetup(use_scm_version=True)\n"}) == ()
    assert generated_version_files({"setup.py": "def (:\n"}) == ()
    assert generated_version_files({"setup.py": PYTEST_SETUP_PY, "pyproject.toml": '[tool.setuptools_scm]\nwrite_to = "src/_pytest/_version.py"\n'}) == ("src/_pytest/_version.py",)
    assert generated_version_files({}) == ()


def test_a_project_s_version_is_its_own_pin_and_0_0_0_without_one():
    assert pinned_version("pytest", ("pluggy==1.5.0", "pytest==8.3.4")) == "8.3.4"
    assert pinned_version("My_Pkg", ("my-pkg==2.0 ; python_version >= '3'",)) == "2.0"
    assert pinned_version("aiohttp", ("pytest==8.3.4", "pytest-aiohttp==1.0.5")) == "0.0.0"
    assert pinned_version(None, ("pytest==8.3.4",)) == "0.0.0"


def test_the_old_way_to_admit_any_version_reads_as_the_name_alone():
    found = project_inputs({"ci/test.txt": "pytz>dev\npytest\n"}, ("ci/test.txt",), (), "fallback")
    assert (found.tests, found.dropped) == (("pytest", "pytz"), ())
