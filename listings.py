import re
from urllib.parse import quote

import requests

TOKEN_URL = "https://auth.domain.com.au/v1/connect/token"
SEARCH_URL = "https://api.domain.com.au/v1/listings/residential/_search"
SCOPE = "api_listings_read"
TIMEOUT_SECONDS = 15

DOMAIN_PROPERTY_TYPES = {
    "Unit/townhouse (strata)": ["ApartmentUnitFlat", "Studio", "Townhouse", "Villa", "NewApartments", "Penthouse"],
    "House (non-strata)": ["House", "SemiDetached", "Duplex", "Terrace"],
}
DOMAIN_URL_TYPES = {"Unit/townhouse (strata)": "apartment", "House (non-strata)": "house"}
REALESTATE_URL_TYPES = {"Unit/townhouse (strata)": "unit+apartment", "House (non-strata)": "house"}


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def domain_search_url(suburb, postcode, dwelling_type, max_price):
    location = f"{slugify(suburb)}-nsw-{postcode}"
    return f"https://www.domain.com.au/sale/{location}/{DOMAIN_URL_TYPES[dwelling_type]}/?price=0-{int(max_price)}"


def realestate_search_url(suburb, postcode, dwelling_type, max_price):
    location = quote(f"{suburb.lower()}, nsw {postcode}", safe=",").replace("%20", "+")
    return (f"https://www.realestate.com.au/buy/property-{REALESTATE_URL_TYPES[dwelling_type]}"
            f"-between-0-{int(max_price)}-in-{location}/list-1")


def get_access_token(client_id, client_secret):
    response = requests.post(
        TOKEN_URL,
        data={"grant_type": "client_credentials", "scope": SCOPE},
        auth=(client_id, client_secret),
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def build_search_body(suburb, postcode, dwelling_type, max_price, min_bedrooms=0, page_size=12):
    body = {
        "listingType": "Sale",
        "propertyTypes": DOMAIN_PROPERTY_TYPES[dwelling_type],
        "maxPrice": int(max_price),
        "locations": [{"state": "NSW", "suburb": suburb, "postCode": str(postcode), "includeSurroundingSuburbs": False}],
        "excludePriceWithheld": True,
        "sort": {"sortKey": "Price", "direction": "Ascending"},
        "pageSize": page_size,
        "pageNumber": 1,
    }
    if min_bedrooms:
        body["minBedrooms"] = min_bedrooms
    return body


def parse_listings(results):
    homes = []
    for item in results:
        listings = [item["listing"]] if item.get("type") == "PropertyListing" and "listing" in item else item.get("listings", [])
        for listing in listings:
            details = listing.get("propertyDetails", {})
            images = [m["url"] for m in listing.get("media", []) if m.get("category") == "Image" and m.get("url")]
            homes.append(
                {
                    "id": listing.get("id"),
                    "address": details.get("displayableAddress", ""),
                    "price": listing.get("priceDetails", {}).get("displayPrice", "Contact agent"),
                    "bedrooms": details.get("bedrooms"),
                    "bathrooms": details.get("bathrooms"),
                    "carspaces": details.get("carspaces"),
                    "property_type": details.get("propertyType", ""),
                    "headline": listing.get("headline", ""),
                    "image": images[0] if images else None,
                    "url": f"https://www.domain.com.au/{listing['listingSlug']}" if listing.get("listingSlug") else None,
                }
            )
    return homes


def search_listings(client_id, client_secret, suburb, postcode, dwelling_type, max_price, min_bedrooms=0, page_size=12):
    token = get_access_token(client_id, client_secret)
    response = requests.post(
        SEARCH_URL,
        json=build_search_body(suburb, postcode, dwelling_type, max_price, min_bedrooms, page_size),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return parse_listings(response.json())
