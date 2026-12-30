def test_intersphinx_cache_limit(app):
    url = 'https://example.org/'
    app.config.intersphinx_cache_limit = -1
    app.config.intersphinx_mapping = {
        'inv': (url, None),
    }
    # load the inventory and check if it's done correctly
    intersphinx_cache: dict[str, InventoryCacheEntry] = {
        url: ('', 0, {}),  # 0 is a timestamp, make sure the entry is expired
    }
    validate_intersphinx_mapping(app, app.config)
    load_mappings(app)

    now = int(time.time())
    for name, (uri, locations) in app.config.intersphinx_mapping.values():
        project = _IntersphinxProject(name=name, target_uri=uri, locations=locations)
        # no need to read from remote
        assert not _fetch_inventory_group(
            project=project,
            cache=intersphinx_cache,
            now=now,
            config=app.config,
            srcdir=app.srcdir,
        )
