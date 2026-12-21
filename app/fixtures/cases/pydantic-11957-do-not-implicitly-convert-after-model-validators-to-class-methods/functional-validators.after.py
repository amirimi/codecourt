def model_validator(
    *,
    mode: Literal['wrap', 'before', 'after'],
) -> Any:
    # [43 lines not shown]
    """

    def dec(f: Any) -> _decorators.PydanticDescriptorProxy[Any]:
        # auto apply the @classmethod decorator (except for *after* validators, which should be instance methods):
        if mode != 'after':
            f = _decorators.ensure_classmethod_based_on_signature(f)
        dec_info = _decorators.ModelValidatorDecoratorInfo(mode=mode)
        return _decorators.PydanticDescriptorProxy(f, dec_info)

    return dec
