# Synthetic extraction examples

SYNTHETIC: invented sentences with invented numbers, used only to exercise the
field-accuracy script before the real dev claims exist. They are not PLFS values, are not
claims anyone made, and are never checked against data. `make validate-claims` does not read
this folder; the dev and test splits are elsewhere.

Format: `id`, `text`, `expected_needs_clarification` and `expected_fields` (the same model as
the dev claim files' `expected_fields`).
