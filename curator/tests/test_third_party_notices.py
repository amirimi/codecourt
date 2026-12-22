"""Every repository the curator can adapt a case from is already in CodeCourt's notices under the licence its profile
names, so a curated case passes CodeCourt's notices check without editing them."""

import re

from curator.adapters.codecourt_contract import Checkout
from curator.adapters.package_data import profile_files
from curator.domain.profile import load_profile

ROW = re.compile(r"^\| `(?P<repository>[^`]+)` \| (?P<spdx>[^|]+?) \|", re.MULTILINE)


def test_every_profile_is_noticed_under_the_licence_it_names(codecourt_main: Checkout):
    noticed = {match["repository"]: match["spdx"] for match in ROW.finditer((codecourt_main.root / "THIRD_PARTY_NOTICES.md").read_text())}
    profiles = [load_profile(entry) for entry in profile_files()]
    mismatched = sorted(profile.repository for profile in profiles if noticed.get(profile.repository) != profile.license)
    assert mismatched == []
