"""What the legal form decides: labels and suggested setup answers, never which modules run.

Decision D9 (revised): modules are switched on by the organisation's answers to the setup
questions ("Do you have members?", "Do you employ people?"). The legal form only chooses
the names of the system roles and of departments, and pre-fills those answers as a
suggestion the person can change.
"""

from dataclasses import dataclass

VEREIN_FORMS = frozenset({"ev", "verein_nicht_eingetragen"})
# Legal forms whose organisations usually have members.
MEMBER_FORMS = VEREIN_FORMS | {"eg"}
# Legal forms that are almost always employers. Only a suggestion.
EMPLOYER_FORMS = frozenset({"gmbh", "ug", "gmbh_co_kg", "ag", "ohg", "kg", "partg", "kdoer"})


@dataclass(frozen=True)
class LegalFormProfile:
    key: str
    role_names: dict[str, str]
    department_label: str
    suggest_has_members: bool
    suggest_employs_people: bool


_ASSOCIATION_ROLES = {
    "vorstand": "Vorstand",
    "kassenwart": "Kassenwart",
    "abteilungsleitung": "Abteilungsleitung",
    "personalverwaltung": "Personalverwaltung",
    "mitarbeiter": "Mitarbeiter",
}
_COMPANY_ROLES = {
    "vorstand": "Geschäftsführung",
    "kassenwart": "Buchhaltung",
    "abteilungsleitung": "Teamleitung",
    "personalverwaltung": "Personalverwaltung",
    "mitarbeiter": "Mitarbeiter",
}
_OWNER_NAME = {
    "einzelunternehmen": "Inhaber/in",
    "ag": "Vorstand",
    "eg": "Vorstand",
    "stiftung": "Vorstand",
    "kdoer": "Leitung",
    "sonstige": "Leitung",
}


def profile(legal_form: str) -> LegalFormProfile:
    association = legal_form in VEREIN_FORMS or legal_form == "stiftung"
    names = dict(_ASSOCIATION_ROLES if association else _COMPANY_ROLES)
    if legal_form in _OWNER_NAME:
        names["vorstand"] = _OWNER_NAME[legal_form]
    return LegalFormProfile(
        key=legal_form,
        role_names=names,
        department_label="Abteilungen" if association else "Teams",
        suggest_has_members=legal_form in MEMBER_FORMS,
        suggest_employs_people=legal_form in EMPLOYER_FORMS,
    )


def modules_for(has_members: bool, employs_people: bool) -> list[str]:
    """The setup answers, and nothing else, decide the people modules."""
    modules = set()
    if has_members:
        modules.add("members")
    if employs_people:
        modules.add("hr")
    return sorted(modules)
