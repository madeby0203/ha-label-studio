# Proposal: batch print from a list

## Why
Label Studio prints one label per click; a Christmas card list or a set of storage labels means printing each by hand (problem.md).

## Solution form
Code in the designer: Casey asked for it built in, not a script, and Emma prints from the same page.

## What changes
- `label_studio/batch.py`: reads CSV or vCard into rows and fills each row into the current label.
- `label_studio/app.py`: `/api/batch` (one label request per row) and `/api/batch/print` (checks every row renders, then prints in order).
- `label_studio/templates/index.html`: a **Print a list** dialog with a preview of every label.
- vCard as well as CSV: the card list lives in Contacts, which exports vCard (Casey, 18 Dec 2026).

## What does not change
Saved lists (slice 2), a live Contacts group as source (slice 3), parcel labels, Home Assistant buttons for batches, the upstream PR (an Outbox item).

## Done artifact
A merged PR on CaseyRo/ha-label-studio with green tests (CSV into a saved template, preview of every label, one print run), checked on cc1:8099 with the fork running there; the upstream PR offered as a separate Outbox item.
