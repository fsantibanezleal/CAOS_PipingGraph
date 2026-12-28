# Public release metadata requirements

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| PRM-01 | When a release input is checked, the guard shall require the static manifest fields for package author, description, classifiers, project links, README and the distribution-wide SPDX expression covering both code and bundled DEXPI assets. | Source manifest refusals and archive metadata mutation tests. |
| PRM-02 | When a wheel, either source distribution metadata copy, or installed distribution is checked, the guard shall require each profile field and the exact UTF-8 README content, accepting LF and CRLF newline forms. Missing, stale, duplicate, unsupported or differently scoped values shall cause refusal. | Independent archive mutations with complete RECORD, mismatched source copies, and fresh installed metadata checks. |
| PRM-03 | When a release is assembled, the source distribution shall include the reviewed software citation as an exact source file, and archive admission shall reject every other unlisted member as before. | Built member inventories, SOURCE manifest test, and unexpected member refusals. |
| PRM-04 | When preparing a candidate, the display, normalized distribution and citation versions shall agree according to their documented formats. The citation shall carry the reviewed author, repository and licenses and shall omit identifiers and a release date until established. | Release version checks, CFF schema validation and explicit source cross-check. |
| PRM-05 | While a candidate awaits its first public release, user documentation shall describe supported source installation and conditional registry installation, identify the Python 3.12 test baseline, scope asset rights, and distinguish pending publisher setup from a published project. | Rendered metadata inspection and source review. |
| PRM-06 | When built archives are admitted, both packages shall install in clean isolated environments, retain exact admitted assets, report the display version, and exercise the existing executable and DEXPI checks. | Isolated wheel and sdist installs, full core and science tests, and archive hash receipts. |

The metadata patch does not alter algorithms, scientific scopes or data contracts.
