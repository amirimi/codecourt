from service.lookup import get_profile
from service.store import ProfileStore

PROFILE_CACHE: dict = {}
STORE = ProfileStore()


def profile_for(request):
    return get_profile(PROFILE_CACHE, STORE, request.tenant_id, request.user_id)
