from illustrator.domain.plan import Cite


def test_every_case_on_main_reads_with_its_events_and_sources(repository):
    keys = repository.practice_order()
    curated = {key for key in keys if (repository.folder(key) / "evidence" / "bundle.json").is_file()}
    assert len(keys) - len(curated) == 15
    for key in keys:
        case = repository.read_case(key)
        assert case.files and case.events
        assert all(source.saved for event in case.events for source in event.sources)
    assert repository.read_case("shared-ssl-context").illustrated


def test_a_citation_resolves_only_to_a_line_shown_exactly_once(repository):
    case = repository.read_case("shared-ssl-context")
    shared = 'pool_kwargs["ssl_context"] = _preloaded_ssl_context'
    assert case.resolve(Cite(path="src/requests/adapters.py", side="new", view=None, text=shared)) is None
    assert case.resolve(Cite(path=None, side=None, view="urllib3", text="context.load_cert_chain(certfile, keyfile)")) is None
    assert "found 0 times" in case.resolve(Cite(path="src/requests/adapters.py", side="old", view=None, text=shared))
    assert "no code view" in case.resolve(Cite(path=None, side=None, view="requirement", text="# Client certificates"))
    assert "neither" in case.resolve(Cite(path="src/requests/adapters.py", side=None, view=None, text=shared))


def test_the_shown_lines_hold_the_diff_and_the_code_views(repository):
    shown = repository.read_case("shared-ssl-context").shown_lines()
    assert any("_preloaded_ssl_context = create_urllib3_context()" in line for line in shown)
    assert any("def ssl_wrap_socket(" in line for line in shown)
    assert not any("Client certificates" in line for line in shown)
