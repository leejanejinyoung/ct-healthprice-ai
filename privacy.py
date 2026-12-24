"""Best-effort, local checks for public price queries. Never log the input."""
import re
import unicodedata

NOTICE = (
    "This looks like it may contain personal information. Please try again with "
    "only the procedure, hospital, plan, medication or public billing code."
)

# These are indicators, not proof of identity. No attempt to repair or echo input.
_INDICATORS = re.compile(r"""
    \b(?:dob|date\s+of\s+birth|birthdate|born\s+on|birth\s+date|ssn|mrn|
        social\s+security|medical\s+record\s*(?:number|no|id)|
        (?:member|subscriber|patient|policy|beneficiary|insurance|medicare|medicaid|group)
        [\s_-]*(?:id(?:entification)?|number|no)|my\s+name\s+is|
        (?:patient|member|full)\s+name|my\s+(?:home\s+)?address\s+is)\b
    | \b(?:member|patient|subscriber|policy|account|medical\s+record)\s*\#
    | \b(?:patient|name|address)\s*[:=]
    | \b(?:dob|mrn|ssn|memberid|patientid)\d
    | \b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2},?\s+\d{4}\b
    | @
    | (?<!\d)\d{3}[-. ]?\d{2}[-. ]?\d{4}(?!\d)
    | (?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}(?!\d)
    | (?<!\d)\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}(?!\d)
    | \b\d{1,6}\s+(?:[\w.'-]+\s+){1,4}(?:street|road|avenue|boulevard|lane|drive|st|rd|ave|blvd|ln|dr)\b
""", re.IGNORECASE | re.VERBOSE)


def contains_identifier(text):
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    return bool(_INDICATORS.search(" ".join(normalized.split())))
