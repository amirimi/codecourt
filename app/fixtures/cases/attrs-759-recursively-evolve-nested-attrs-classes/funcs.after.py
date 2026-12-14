def has(cls):
    # [8 lines not shown]
    return getattr(cls, "__attrs_attrs__", None) is not None


def evolve(inst, **changes):
    """
    Create a new instance, based on *inst* with *changes* applied.

    :param inst: Instance of a class with ``attrs`` attributes.
    :param changes: Keyword changes in the new copy.  Nested ``attrs`` classes
       can be updated by passing (nested) dicts of values.

    :return: A copy of inst with *changes* incorporated.

    # [9 lines not shown]
    for a in attrs:
        if not a.init:
            continue
        attr_name = a.name  # To deal with private attributes.
        init_name = attr_name if attr_name[0] != "_" else attr_name[1:]
        value = getattr(inst, attr_name)
        if init_name not in changes:
            # Add original value to changes
            changes[init_name] = value
        elif has(value):
            # Evolve nested attrs classes
            changes[init_name] = evolve(value, **changes[init_name])

    return cls(**changes)
