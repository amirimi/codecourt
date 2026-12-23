# Third-party notices

CodeCourt's own code is under the [MIT License](LICENSE). Its cases and test fixtures copy files, excerpts and diffs from the open-source projects below, each under that project's licence. The full licence text of each project, and its `NOTICE` file when it has one, is in `licenses/<owner>-<repository>/`. The cases link the commits and pull requests they copy from.

| Repository | Licence | Copied into |
| --- | --- | --- |
| `django/django` | BSD-3-Clause | `app/fixtures/cases/django-cache-sentinel-header/`, `app/fixtures/cases/django-message-header-parser/` |
| `grpc/grpc-go` | Apache-2.0 | `app/fixtures/cases/grpc-close-outside-pool-lock/` |
| `kubernetes/kubernetes` | Apache-2.0 | `app/fixtures/cases/kubernetes-bounded-event-workers/` |
| `prometheus/client_golang` | Apache-2.0 | `app/fixtures/cases/prometheus-fresh-label-map/` |
| `psf/requests` | Apache-2.0 | `app/fixtures/cases/netrc-hostname-lookup/`, `app/fixtures/cases/redirect-auth-default-ports/`, `app/fixtures/cases/redirect-auth-root-uri/`, `app/fixtures/cases/requests-6644-trim-excess-leading-path-separators/`, `app/fixtures/cases/requests-7315-preserve-leading-slashes-in-request-path-url/`, `app/fixtures/cases/shared-ssl-context/`, `curator/tests/golden/` |
| `pypa/packaging` | BSD-2-Clause | `app/fixtures/cases/packaging-607-refactor-generic-api-to-use-ext-suffix/`. The project offers Apache-2.0 or BSD-2-Clause, and CodeCourt reuses it under BSD-2-Clause |
| `github/explore` | CC-BY-4.0 | `app/fixtures/topic_aliases.json`, with topic names and aliases taken from GitHub's explore topics |

## Fonts and icons

The link preview cards embed two fonts and four icons. The logo's wordmark is outlined from Schibsted Grotesk.

| Repository | Licence | Copied into |
| --- | --- | --- |
| `schibsted/schibsted-grotesk` | OFL-1.1 | `frontend/og/fonts/`, `docs/assets/logo/` |
| `IBM/plex` | OFL-1.1 | `frontend/og/fonts/` |
| `primer/octicons` | MIT | `frontend/og/card.html` |

## Curator profiles

The curator in `curator/` can adapt new cases from these projects. A row here covers the cases it delivers from them.

| Repository | Licence | Copied into |
| --- | --- | --- |
| `agronholm/anyio` | MIT | Cases the curator delivers |
| `aio-libs/aiohttp` | Apache-2.0 | Cases the curator delivers |
| `celery/kombu` | BSD-3-Clause | Cases the curator delivers |
| `encode/httpx` | BSD-3-Clause | Cases the curator delivers |
| `encode/uvicorn` | BSD-3-Clause | Cases the curator delivers |
| `jd/tenacity` | Apache-2.0 | Cases the curator delivers |
| `jpadilla/pyjwt` | MIT | Cases the curator delivers |
| `Kludex/starlette` | BSD-3-Clause | Cases the curator delivers |
| `marshmallow-code/marshmallow` | MIT | Cases the curator delivers |
| `more-itertools/more-itertools` | MIT | Cases the curator delivers |
| `pallets/click` | BSD-3-Clause | Cases the curator delivers |
| `pallets/jinja` | BSD-3-Clause | Cases the curator delivers |
| `pallets/quart` | MIT | Cases the curator delivers |
| `pallets/werkzeug` | BSD-3-Clause | Cases the curator delivers |
| `prometheus/prometheus` | Apache-2.0 | Cases the curator delivers |
| `pydantic/pydantic` | MIT | Cases the curator delivers |
| `pytest-dev/pytest` | MIT | Cases the curator delivers |
| `python-attrs/attrs` | MIT | Cases the curator delivers |
| `python-jsonschema/jsonschema` | MIT | Cases the curator delivers |
| `sphinx-doc/sphinx` | BSD-2-Clause | Cases the curator delivers |
| `urllib3/urllib3` | MIT | Cases the curator delivers |

`grpc/grpc-go`, `psf/requests` and `pypa/packaging` have curator profiles too, and the first table lists them. The curator's cases from them are covered by those rows.
