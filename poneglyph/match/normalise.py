"""The one normalisation function for names stored in the alias tables.

Steps, in order:
  1. Unicode NFKC (full-width letters become ASCII) and case-folding.
  2. "&" becomes " and ".
  3. Every character that is not a letter or digit becomes a space.
  4. Runs of spaces collapse to one; leading/trailing spaces are removed.

It is deliberately not fuzzy: "Tamilnadu" and "Tamil Nadu" stay different, so each real
spelling needs its own alias row. The output always satisfies the alias CHECK constraint
(non-empty, lower case, trimmed).
"""

import unicodedata


def normalise_name(text: str) -> str:
    """Normalise a place or metric name for alias lookup. Raises ValueError if nothing is left."""
    folded = unicodedata.normalize("NFKC", text).casefold().replace("&", " and ")
    letters_digits_spaces = "".join(ch if ch.isalnum() else " " for ch in folded)
    result = " ".join(letters_digits_spaces.split())
    if result == "" or result == "and":
        raise ValueError(f"name has no letters or digits: {text!r}")
    return result
