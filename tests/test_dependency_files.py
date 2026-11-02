"""Reading direct dependencies from the dependency files at a repository's root, reduced to their common names."""

import pytest

from app.dependency_files import dependencies_in, parser_for


def names(filename: str, text: str) -> list[str]:
    return sorted(dependencies_in(filename, text))


def test_pyproject_lists_project_and_poetry_dependencies_with_pip_normalised_names():
    text = """
[project]
dependencies = ["FastAPI>=0.110", "six", "pydantic_settings[dotenv]==2.1 ; python_version >= '3.11'"]
[project.optional-dependencies]
dev = ["pytest"]
[tool.poetry.dependencies]
python = "^3.12"
Django = "^5.0"
"""
    assert names("pyproject.toml", text) == ["django", "fastapi", "pydantic-settings", "six"]


def test_requirements_skip_comments_options_and_urls():
    text = "# web\nflask==3.0\n-r base.txt\n--index-url https://x\ngit+https://github.com/a/b.git\nrequests[socks] >= 2\n\n"
    assert names("requirements.txt", text) == ["flask", "requests"]


def test_pipfile_lists_packages_only():
    assert names("Pipfile", "[packages]\nrequests = '*'\n[dev-packages]\npytest = '*'\n") == ["requests"]


def test_go_mod_keeps_direct_requirements_by_their_last_path_element():
    text = """module example.com/svc
require github.com/gin-gonic/gin v1.9.1
require (
\tgithub.com/redis/go-redis/v9 v9.5.1
\tgolang.org/x/sync v0.7.0 // indirect
\tgoogle.golang.org/grpc v1.64.0
)
"""
    assert names("go.mod", text) == ["gin", "go-redis", "grpc"]


def test_package_json_counts_dependencies_and_dev_dependencies_with_scopes_kept():
    text = '{"dependencies": {"react": "^18", "@nestjs/core": "^10"}, "devDependencies": {"jest": "^29"}, "peerDependencies": {"vue": "*"}}'
    assert names("package.json", text) == ["jest", "nestjs", "react"]


def test_cargo_toml_lists_its_dependencies_table():
    assert names("Cargo.toml", '[dependencies]\ntokio = { version = "1" }\nserde = "1"\n[dev-dependencies]\ncriterion = "0.5"\n') == ["serde", "tokio"]


def test_maven_and_gradle_keep_the_artifact():
    pom = """<project><dependencies>
<dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId></dependency>
<dependency><groupId>junit</groupId><artifactId>junit</artifactId><scope>test</scope></dependency>
</dependencies></project>"""
    assert names("pom.xml", pom) == ["junit", "spring-boot-starter-web"]
    gradle = """dependencies {
    implementation("io.ktor:ktor-server-core:2.3.0")
    testImplementation 'org.junit.jupiter:junit-jupiter:5.10.0'
}"""
    assert names("build.gradle.kts", gradle) == ["junit-jupiter", "ktor-server-core"]
    assert names("build.gradle", gradle) == ["junit-jupiter", "ktor-server-core"]


def test_gemfile_composer_and_csproj():
    assert names("Gemfile", "source 'https://rubygems.org'\ngem 'rails', '~> 7.1'\n  gem \"sidekiq\"\n") == ["rails", "sidekiq"]
    composer = '{"require": {"php": "^8.2", "ext-json": "*", "laravel/framework": "^11", "guzzlehttp/guzzle": "^7"}}'
    assert names("composer.json", composer) == ["guzzlehttp", "laravel"]
    csproj = '<Project><ItemGroup><PackageReference Include="Newtonsoft.Json" Version="13" /></ItemGroup></Project>'
    assert names("Api.csproj", csproj) == ["newtonsoft-json"]


def test_lockfiles_and_unknown_files_are_not_dependency_files():
    for filename in ("uv.lock", "package-lock.json", "go.sum", "Cargo.lock", "README.md", "setup.py"):
        assert parser_for(filename) is None


@pytest.mark.parametrize("filename", ["pyproject.toml", "package.json", "Cargo.toml", "composer.json", "Pipfile"])
def test_a_file_that_does_not_parse_contributes_nothing(filename):
    assert dependencies_in(filename, "{{{ not valid ]]]") == frozenset()
