@pytest.mark.sphinx('linkcheck', testroot='linkcheck-localserver-warn-redirects')
def test_linkcheck_allowed_redirects(app: SphinxTestApp) -> None:
    with serve_application(app, make_redirect_handler(support_head=False)) as address:
        app.config.linkcheck_allowed_redirects = {f'http://{address}/.*1': '.*'}
        compile_linkcheck_allowed_redirects(app, app.config)
        app.build()

    with open(app.outdir / 'output.json', encoding='utf-8') as fp:
        rows = [json.loads(l) for l in fp]

    assert len(rows) == 2
    records = {row['uri']: row for row in rows}
    assert records[f'http://{address}/path1']['status'] == 'working'
    assert records[f'http://{address}/path2'] == {
        'filename': 'index.rst',
        'lineno': 3,
        'status': 'redirected',
        'code': 302,
        'uri': f'http://{address}/path2',
        'info': f'http://{address}/?redirected=1',
    }

    assert (
        f'index.rst:3: WARNING: redirect  http://{address}/path2 - with Found to '
        f'http://{address}/?redirected=1\n'
    ) in strip_escape_sequences(app.warning.getvalue())
    assert len(app.warning.getvalue().splitlines()) == 1
