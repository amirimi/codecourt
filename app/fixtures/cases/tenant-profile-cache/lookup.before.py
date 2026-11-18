def get_profile(cache, store, tenant_id, user_id):
    return store.load(tenant_id, user_id)
