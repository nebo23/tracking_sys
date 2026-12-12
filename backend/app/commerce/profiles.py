"""The store providers of the commerce boundary (specifications 021-B1.1 to 021-B2.2).

One profile per store provider. It gives:
- the revenue evidence intake that a store's postings carry, which disconnect erasure also uses;
- the source account of its evidence (<prefix>:<store key>);
- the reference family of its facts;
- the account attribute and form of the store key its pages carry;
- whether posting is gated (021-B2.1, D-141 (4)): every fact of a gated store is recorded and
  none posts, until a reviewed pull request opens the gate with an approved mapping;
- whether the store key is the connection's own account ID, which every page must then match;
- the account attribute that carries the store's type, which refreshes the connection's kind.

A synthetic twin shares its live provider's profile, so tests exercise the same evidence terms.
"""

import re
from dataclasses import dataclass

from app.commerce.shopify_api import GID

STORE_ADDRESS = re.compile(
    r"(?=.{1,128}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+"
    r"(/[A-Za-z0-9._~-]+)*"
)


@dataclass(frozen=True)
class Profile:
    intake: str
    prefix: str
    reference: re.Pattern[str]
    account_attribute: str
    account: re.Pattern[str]
    gated: bool = False
    bound_account: bool = False
    kind_attribute: str | None = None

    def source_account(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    def valid_key(self, key: object) -> bool:
        return isinstance(key, str) and self.account.fullmatch(key) is not None


SHOPIFY = Profile("shopify", "shopify", GID, "shop_id", re.compile(r"[0-9]{1,20}"))
# 021-B1.2: the store key is the normalized address without its scheme (host[/path]).
WOOCOMMERCE = Profile(
    "woocommerce",
    "woocommerce",
    re.compile(r"woocommerce:(order|refund):[1-9][0-9]{0,19}"),
    "store",
    STORE_ADDRESS,
)
# 021-B2.1: the store key is Salla's numeric store ID, which is also the connection's account
# ID; posting is gated until the owner approves a mapping from the demo-store experiment.
SALLA = Profile(
    "salla",
    "salla",
    re.compile(r"salla:order:[1-9][0-9]{0,19}"),
    "store_id",
    re.compile(r"[1-9][0-9]{0,19}"),
    gated=True,
    bound_account=True,
    kind_attribute="store_type",
)
# 021-B2.2: the store key is Zid's numeric store ID, which is also the connection's account ID;
# posting is gated until the owner approves a mapping from the development-store check. Zid
# states no store type, so no account attribute carries one.
ZID = Profile(
    "zid",
    "zid",
    re.compile(r"zid:order:[1-9][0-9]{0,19}"),
    "store_id",
    re.compile(r"[1-9][0-9]{0,19}"),
    gated=True,
    bound_account=True,
)
PROFILES = {
    "synthetic_shopify": SHOPIFY,
    "shopify": SHOPIFY,
    "synthetic_woocommerce": WOOCOMMERCE,
    "woocommerce": WOOCOMMERCE,
    "synthetic_salla": SALLA,
    "salla": SALLA,
    "synthetic_zid": ZID,
    "zid": ZID,
}
INTAKES = tuple(sorted({profile.intake for profile in PROFILES.values()}))


def profile_of(provider: str) -> Profile:
    profile = PROFILES.get(provider)
    if profile is None:
        raise ValueError("Not a store provider.")
    return profile


__all__ = [
    "INTAKES",
    "PROFILES",
    "SALLA",
    "SHOPIFY",
    "WOOCOMMERCE",
    "ZID",
    "Profile",
    "profile_of",
]
