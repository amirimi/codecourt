def validate_intersphinx_mapping(app: Sphinx, config: Config) -> None:
    # [17 lines not shown]
    for name, value in config.intersphinx_mapping.copy().items():
        # ensure that intersphinx projects are always named
        # [53 lines not shown]
        for target in (inv if isinstance(inv, (tuple | list)) else (inv,)):
        # [20 lines not shown]


def _fetch_inventory_group(
    *,
    project: _IntersphinxProject,
    cache: dict[InventoryURI, InventoryCacheEntry],
    now: int,
    config: Config,
    srcdir: Path,
) -> bool:
    if config.intersphinx_cache_limit < 0:
        cache_time = now - config.intersphinx_cache_limit * 86400
    else:
        cache_time = 0

    updated = False
    failures = []

    for location in project.locations:
        # location is either None or a non-empty string
        inv = f'{project.target_uri}/{INVENTORY_FILENAME}' if location is None else location

        # decide whether the inventory must be read: always read local
        # files; remote ones only if the cache time is expired
        if (
            '://' not in inv
            or project.target_uri not in cache
            or cache[project.target_uri][1] < cache_time
        ):
            LOGGER.info(__("loading intersphinx inventory '%s' from %s ..."),
                        project.name, _get_safe_url(inv))
                        # [29 lines not shown]
