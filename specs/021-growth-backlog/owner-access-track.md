# Spec 021: the owner's access track (HE-08)

Status: started on 2026-11-29 under D-120, which approves HE-08 of the [hybrid connect engine](hybrid-connect-engine.md): the owner's access track runs in parallel with the code. Every step below is the owner's action at a provider or a registrar. Connect submits nothing on the owner's behalf, and the implementing model performs none of these steps. A purchase, such as a domain or hosting, is spending and is asked separately (D-120 (3)).

Whether a customer can connect in one click depends on these steps, not on code. Until a provider's review lets any account connect, the [provider catalog](../../docs/engineering/connectors.md#provider-manifest-and-catalog-021-h1) offers it as **Test accounts only**. Once a review is approved, the operator adds the provider to `TRACKING_CONNECTOR_CUSTOMER_ACCESS` in the ignored `.env`, and the catalog offers it as available.

| Step | Where | What the owner does | What it unlocks | Status on 2026-11-29 |
|---|---|---|---|---|
| 1 | Public domain, HTTPS hosting and published texts (Spec 020, legal texts) | Choose the public domain, then publish the terms, the privacy policy and the data deletion instructions on it | Every provider review below asks for public HTTPS pages, callbacks and webhooks; Meta and Google review the privacy policy | Not started; the domain and hosting are spending, asked separately |
| 2 | Meta: Business Verification and App Review (010-D) | Verify the business in Meta Business Manager, then request Advanced Access for `instagram_business_basic` and `instagram_business_manage_insights`, with a screen recording of each permission in use | Instagram Business and Creator accounts without a role on Connect's app | Not started |
| 3 | Google Cloud project `connectapp`: verification and the YouTube audit (011-D) | Brand and sensitive-scope verification, the YouTube API Services audit and a quota extension, then the publishing status "In production" | YouTube channels without being listed test users, and authorizations that do not expire after 7 days | Not started; changing the publishing status also affects Google sign-in and the Gmail sender (a separate decision) |
| 4 | Shopify Partners (B1.1 owner smoke check) | A Partner account, a development store and Connect's app, with `read_all_orders` requested only when needed | The owner-operated read-only check of B1.1 | Not started |
| 5 | Facebook Login for Business (IG-P, B4.1) | To be stated by the IG-P fact sheet: Meta's Business Discovery reads public profiles through a login route the fact sheet verifies | Instagram public profiles by username (IG-P), Facebook Pages (B4.1) | Waiting for the IG-P fact sheet |
| 6 | TikTok for Developers and TikTok API for Business (B4.2) | A developer app in its sandbox, then the Organic API request with demonstration videos for each scope (HE-06) | TikTok account and post insights | Not started |
| 7 | Google Ads API (B3.2) | A developer token from a Google Ads manager account, at the access level the B3.2 fact sheet names | Read-only Google Ads measurement | Not started (Wave B) |

Each provider unit's live-check guide (D-120 (f)) names the exact settings, callbacks and checks for that provider once its synthetic verification passes. This page records only what the owner starts and its status; update it when a step changes.
