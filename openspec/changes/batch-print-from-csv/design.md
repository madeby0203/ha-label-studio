# Design: batch print from a list

## Approach
The list is read on the server, so parsing is tested in Python. `batch.labels(label, source, filename)` returns the columns and one label request per row: `{Column}` placeholders in any string field are filled (case-insensitive, Home Assistant's `{{ }}` left alone, lines emptied by a placeholder dropped); with no placeholder, the row's values become the text. CSV uses the stdlib sniffer for comma, semicolon or tab and strips a BOM. vCard is read line by line: unfolded, Apple's grouped properties, the HOME address first, City as "postcode town".

The page sends the designer's current label with the file's text to `/api/batch`, then previews each label through the existing `/api/preview`, one at a time. Print sends the same body to `/api/batch/print`, which renders every row first and prints nothing if one fails, then prints each through `print_request` in row order.

## Touches
| System or repo | Change |
| --- | --- |
| CaseyRo/ha-label-studio | batch.py, two routes, dialog, docs, 1.2.0 |
| cc1 `~/dev/label-studio` | compose builds the fork instead of pulling the upstream image |

## Decisions taken
- vCard as well as CSV (Casey, 18 Dec 2026).
- The batch uses the label as shown in the designer; a saved template is used by loading it first.
- At most 500 rows per batch.

## Decisions deferred
- Saved lists and a live Contacts source: slices 2 and 3, Casey decides when.

## Risks
- vCard 2.1 quoted-printable is not decoded; Contacts exports 3.0, so it does not occur there.
