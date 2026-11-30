import pytest

from clinic_api.names import name_key, same_person


@pytest.mark.parametrize("forms", [
    ("Aditya", "आदित्य", "ଆଦିତ୍ୟ", "Adittya", "Aditya ji"),
    ("Ruby", "रूबी", "ରୁବି", "श्रीमती रूबी जी", "Ruby Sharma"),
    ("Rohan", "रोहन", "ରୋହନ"),
    ("Suresh", "सुरेश", "ସୁରେଶ"),
    ("Ananya", "अनन्या", "ଅନନ୍ୟା"),
    ("Kavita", "कविता", "କବିତା"),
    ("Lakshmi", "लक्ष्मी", "ଲକ୍ଷ୍ମୀ"),
    ("Vijay", "विजय"),
    ("Gowda", "गौड़ा"),
])
def test_same_person_across_scripts(forms):
    keys = [name_key(f) for f in forms]
    assert all(keys), forms
    assert all(same_person(keys[0], k) for k in keys), list(zip(forms, keys))


@pytest.mark.parametrize("a,b", [("Aditya", "Ruby"), ("Rohan", "Ruby"), ("Ramesh", "Suresh"), ("सीता", "गीता"), ("Anna", "Ananya")])
def test_different_people(a, b):
    assert not same_person(name_key(a), name_key(b))


def test_empty_names():
    assert name_key(None) == name_key("") == name_key("  ") == name_key("जी") == ""
    assert not same_person("", "")
