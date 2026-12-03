import pytest

from backend.app.jobs.geography import assess_geography, explicit_regions, target_countries


@pytest.mark.parametrize(("label", "countries", "regions", "expected"), [
    ("US only", ("ES",), (), "incompatible"),
    ("Canada and Germany", ("DE", "ES"), (), "verified"),
    ("Canada and Germany", ("ES", "FR"), (), "incompatible"),
    ("United States, Canada", (), ("europe",), "incompatible"),
    ("United Kingdom (UK)", (), ("eu",), "incompatible"),
    ("United Kingdom (UK)", (), ("europe",), "verified"),
    ("Europe (EU only)", ("GB",), (), "incompatible"),
    ("EU/EEA", ("NO",), (), "verified"),
    ("EU", ("NO",), (), "incompatible"),
    ("Europe", ("CH",), (), "verified"),
    ("EMEA", ("AE",), (), "verified"),
    ("Europe", ("AE",), (), "incompatible"),
    ("Kenya", (), ("emea",), "verified"),
    ("Kenya", (), ("europe",), "incompatible"),
    ("Remote - Worldwide (except Spain and France)", ("ES", "FR"), (), "incompatible"),
    ("Worldwide except Canada", ("ES",), (), "verified"),
    ("Worldwide except certain territories", ("ES",), (), "unknown"),
    ("US or ask recruiter", ("ES",), (), "unknown"),
    ("Remote", ("ES",), (), "unknown"),
    (None, ("ES",), (), "unknown"),
])
def test_remote_eligibility(label, countries, regions, expected):
    assert assess_geography(label, None, target_countries(countries, regions)) == expected


def test_region_detection_does_not_infer_member_countries():
    assert explicit_regions("Remote developer in the European Union or EMEA") == ("eu", "emea")
    assert explicit_regions("Developer remoto en Europa") == ("europe",)
