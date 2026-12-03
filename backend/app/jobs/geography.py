import re
import unicodedata
from typing import Literal

Country = Literal[
    "AD", "AL", "AM", "AT", "AU", "AZ", "BA", "BE", "BG", "BR", "BY", "CA", "CH",
    "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GB", "GE", "GR", "HR", "HU",
    "IE", "IN", "IS", "IT", "JP", "LI", "LT", "LU", "LV", "MC", "MD", "ME", "MK",
    "MT", "MX", "NL", "NO", "NZ", "PL", "PT", "RO", "RS", "RU", "SE", "SG", "SI",
    "SK", "SM", "TR", "UA", "US", "VA", "XK", "AE", "EG", "IL", "MA", "SA", "ZA",
    "AR", "BD", "BH", "CL", "CN", "CO", "DZ", "GH", "HK", "ID", "JO", "KE", "KR",
    "KW", "LB", "MY", "NG", "NP", "OM", "PE", "PH", "PK", "QA", "TH", "TN", "TW", "VN",
]
Region = Literal["europe", "eu", "emea", "worldwide"]
Eligibility = Literal["verified", "incompatible", "unknown"]

EU = frozenset("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())
EEA = EU | frozenset({"IS", "LI", "NO"})
EUROPE = EU | frozenset("AD AL BA BY CH GB IS LI MC MD ME MK NO RS RU SM TR UA VA XK".split())
# EMEA includes Europe, Africa, and the Middle East. Borderline labels are
# left unverified unless the provider names a supported country or region.
EMEA = EUROPE | frozenset("AE AM AZ BH DZ EG GE GH IL JO KE KW LB MA NG OM QA SA TN ZA".split())
COUNTRY_ALIASES = {
    code: tuple(names.split("|"))
    for code, names in {
        "AD": "andorra", "AL": "albania", "AM": "armenia", "AT": "austria",
        "AU": "australia", "AZ": "azerbaijan", "BA": "bosnia and herzegovina|bosnia",
        "BE": "belgium|belgique|belgica", "BG": "bulgaria", "BR": "brazil",
        "BY": "belarus", "CA": "canada", "CH": "switzerland|suisse|suiza|schweiz",
        "CY": "cyprus", "CZ": "czech republic|czechia", "DE": "germany|alemania|allemagne|deutschland",
        "DK": "denmark", "EE": "estonia", "ES": "spain|espana|espagne",
        "FI": "finland", "FR": "france|francia", "GB": "uk|united kingdom|great britain|england|reino unido|royaume-uni",
        "GE": "georgia", "GR": "greece", "HR": "croatia", "HU": "hungary",
        "IE": "ireland|irlanda|irlande", "IN": "india", "IS": "iceland",
        "IT": "italy|italia|italie", "JP": "japan", "LI": "liechtenstein",
        "LT": "lithuania", "LU": "luxembourg", "LV": "latvia", "MC": "monaco",
        "MD": "moldova", "ME": "montenegro", "MK": "north macedonia",
        "MT": "malta", "MX": "mexico", "NL": "netherlands|the netherlands|holland|paises bajos|pays-bas",
        "NO": "norway", "NZ": "new zealand", "PL": "poland",
        "PT": "portugal", "RO": "romania", "RS": "serbia", "RU": "russia",
        "SE": "sweden", "SG": "singapore", "SI": "slovenia", "SK": "slovakia",
        "SM": "san marino", "TR": "turkey|turkiye", "UA": "ukraine",
        "US": "usa|u.s.|u.s.a.|united states|united states of america",
        "VA": "vatican city", "XK": "kosovo", "AE": "uae|united arab emirates",
        "EG": "egypt", "IL": "israel", "MA": "morocco", "SA": "saudi arabia", "ZA": "south africa",
        "AR": "argentina", "BD": "bangladesh", "BH": "bahrain", "CL": "chile", "CN": "china",
        "CO": "colombia", "DZ": "algeria", "GH": "ghana", "HK": "hong kong", "ID": "indonesia",
        "JO": "jordan", "KE": "kenya", "KR": "south korea|korea", "KW": "kuwait", "LB": "lebanon",
        "MY": "malaysia", "NG": "nigeria", "NP": "nepal", "OM": "oman", "PE": "peru",
        "PH": "philippines", "PK": "pakistan", "QA": "qatar", "TH": "thailand",
        "TN": "tunisia", "TW": "taiwan", "VN": "vietnam",
    }.items()
}
COUNTRIES = frozenset(COUNTRY_ALIASES)
REGIONS = {"europe": EUROPE, "eu": EU, "emea": EMEA, "worldwide": COUNTRIES}
REGION_ALIASES = {
    "worldwide": "worldwide", "global": "worldwide", "anywhere": "worldwide",
    "anywhere in the world": "worldwide", "mundial": "worldwide",
    "emea": "emea", "europe": "europe", "europa": "europe", "european union": "eu",
    "union europea": "eu", "union europeenne": "eu", "eu": "eu", "ue": "eu",
}
OTHER_COVERAGE = {
    "north america": frozenset({"US", "CA", "MX"}),
    "latam": frozenset({"MX", "BR", "AR", "CL", "CO", "PE"}),
    "latin america": frozenset({"MX", "BR", "AR", "CL", "CO", "PE"}),
    "apac": frozenset("AU BD CN HK ID IN JP KR MY NP NZ PH PK SG TH TW VN".split()),
    "eea": EEA, "european economic area": EEA,
}
LABELS = {
    **{alias: frozenset({code}) for code, aliases in COUNTRY_ALIASES.items() for alias in (code.lower(), *aliases)},
    **{alias: REGIONS[region] for alias, region in REGION_ALIASES.items()},
    **OTHER_COVERAGE,
}


def geography_text(value: str) -> str:
    return " ".join(
        "".join(char for char in unicodedata.normalize("NFKD", value.casefold())
                if not unicodedata.combining(char)).split()
    )


def explicit_regions(query: str) -> tuple[Region, ...]:
    text = geography_text(query)
    if re.search(r"\b(?:except|excluding|outside|excepto|fuera de|hors|sauf)\b", text):
        return ()
    aliases = "|".join(re.escape(alias) for alias in sorted(REGION_ALIASES, key=len, reverse=True))
    return tuple(dict.fromkeys(REGION_ALIASES[match] for match in re.findall(
        rf"(?<!\w)(?:{aliases})(?!\w)", text,
    )))


def mentioned_country(query: str, country: Country) -> bool:
    text = geography_text(query)
    return any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text) for alias in COUNTRY_ALIASES[country]) or bool(
        re.search(rf"(?<!\w){country}(?!\w)", query)
    )


def target_countries(countries: tuple[Country, ...], regions: tuple[Region, ...]) -> frozenset[str]:
    return frozenset(countries).union(*(REGIONS[region] for region in regions))


def coverage(value: str) -> tuple[frozenset[str], bool]:
    value = geography_text(value)
    value = re.sub(
        r"^(?:remote\s*[-–—:]\s*|(?:remote|anywhere)\s+(?:in|from|within)\s+|based in\s+)", "", value
    )
    value = re.sub(r"\s+only[.!]?$", "", value).strip(" .")
    if value in LABELS:
        return LABELS[value], True
    labels = [label.strip(" .") for label in re.split(r"\s*(?:[,;/|&+]|\b(?:and|or|y|et)\b)\s*", value)]
    return frozenset().union(*(LABELS[label] for label in labels if label in LABELS)), bool(
        labels and all(label in LABELS for label in labels)
    )


def assess_geography(
    remote_label: str | None, country: Country | None, requested: frozenset[str]
) -> Eligibility:
    if not requested:
        return "unknown"
    if not remote_label:
        if country:
            return "verified" if country in requested else "incompatible"
        return "unknown"
    label = geography_text(remote_label)
    qualifier = re.fullmatch(r"(.+?)\s*\(([^()]*)\)", label)
    if qualifier:
        base, modifier = qualifier.groups()
        area, area_known = coverage(base)
        subarea, subarea_known = coverage(modifier)
        if area_known and subarea_known and subarea <= area:
            label = modifier
    label = label.replace("(", " ").replace(")", " ")
    parts = re.split(
        r"\s+(?:except for|excluding residents of|except|excluding|excepto|sauf)\s+", label, maxsplit=1
    )
    included, complete = coverage(parts[0])
    excluded, exclusions_known = coverage(parts[1]) if len(parts) == 2 else (frozenset(), True)
    if requested <= excluded:
        return "incompatible"
    if not exclusions_known:
        return "unknown"
    if (included - excluded) & requested:
        return "verified"
    return "incompatible" if complete else "unknown"
