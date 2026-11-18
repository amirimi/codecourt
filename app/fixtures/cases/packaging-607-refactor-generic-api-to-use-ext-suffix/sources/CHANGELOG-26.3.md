* Raise ``InvalidTag`` from ``parse_tag()`` for tags with the wrong number of
  components. (:pull:`1238`)
* Reject empty tag components in ``parse_wheel_filename()`` and
  ``parse_tag()``. (:pull:`1234`)
* Reject an empty project name in the wheel and sdist filename parsers.
  (:pull:`1305`)
* Reject wheel filenames with a trailing newline. (:pull:`1341`)
* Reject wheel tags whose interpreter component is not an identifier.
  (:issue:`577`)
* ``is_normalized_name`` now rejects names with collapsed double hyphens like
  ``a--b``. (:pull:`1230`)
* Fix duplicate explicit ``abi3t`` tags. (:pull:`1245`)
* Forward the ``warn`` argument to ``generic_tags()`` in ``sys_tags()``.
  (:pull:`1264`)
* Raise ``SystemError`` for an empty or malformed CPython ``EXT_SUFFIX``.
  (:pull:`1271`, :pull:`1301`)
* Fix a typo in the macOS ``fat3`` architecture name (was ``fat32``).
  (:pull:`1199`)
