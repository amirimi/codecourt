def get_profile(cache, store, tenant_id, user_id):
    if user_id in cache:
        return cache[user_id]
    profile = store.load(tenant_id, user_id)
    cache[user_id] = profile
    return profile
