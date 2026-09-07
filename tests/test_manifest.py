from app.main import parse_manifest


def test_go_manifest_parser_retains_block_and_single_line_requirements():
    manifest = """
module example.com/service

go 1.24

require (
    google.golang.org/grpc v1.75.0
    github.com/prometheus/client_golang v1.17.0 // indirect
)
require github.com/stretchr/testify v1.11.1
require golang.org/x/net v0.43.0 // indirect
"""

    assert parse_manifest(manifest) == [
        "github.com/prometheus/client_golang",
        "github.com/stretchr/testify",
        "golang.org/x/net",
        "google.golang.org/grpc",
    ]


def test_requirements_manifest_normalizes_direct_package_names():
    manifest = """
Django==5.2
requests[socks]>=2.32
my_package~=1.4  # application dependency
-r constraints.txt
https://example.com/archive.whl
"""

    assert parse_manifest(manifest) == ["django", "my-package", "requests"]
