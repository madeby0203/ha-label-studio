# Problem: Label Studio prints one label at a time; a list should print as a batch

Card: COS-798 · Project: personal · Shape: feature · Domain: complicated

## Background
Slice 1 of COS-797. Wayfinder graduated "label batches" on 18 Dec 2026; the idea file is
`~/dev/label-studio/docs/ideas/label-batches.md` (destination, slices, out of scope). Capture: "load a CSV
(one row per label) into a saved template's fields, preview every label, print them all in one run.
Covers addressing a stack of envelopes (Christmas cards) and printing a set of house labels. Built into
the designer, no one-off script." Casey: "no hacking, building please." Casey and Emma both print.

## Current state
- Label Studio runs on cc1 at http://cc1:8099 from `~/dev/label-studio` (image
  `ghcr.io/madeby0203/ha-label-studio:1.1.1`, prints on the DYMO LabelWriter 450 through `dymo_forward.py`,
  99010 roll, 89 x 28 mm). This repo is Casey's fork; cc1 does not run it yet.
- Saved templates exist (`/api/templates`, `templates.json`); a template holds every designer field
  (`fields` in `label_studio/templates/index.html`: text, icon, qr, label_size, copies, ...).
- `print_request` in `label_studio/app.py` already prints a saved template with fields overridden per call
  ("Fields sent along with the template name override the saved ones"); `/api/preview` renders any request.
- Nothing reads a CSV, nothing previews or prints more than one distinct label per click; `copies` only
  repeats the same label.
- A four-line address fits legibly on the 99010 label (checked with `/api/preview`, 18 Dec 2026).

## Goal
A list of rows becomes a stack of printed labels in one run from the designer, each row filling one label.

## Success criterion
From http://cc1:8099 on their own devices, Casey or Emma loads a CSV of at least 10 rows into a saved
template, sees all labels in a preview before printing, and one Print brings all of them out of cc1's
DYMO in row order; a row that cannot be rendered is reported before anything prints.

## Appetite
5

## Out of scope
- Saved lists to tick off and reprint (slice 2) and a Contacts group as the source (slice 3).
- DHL or other parcel labels (the 450 cannot print them), an address book editor, Home Assistant/MQTT
  buttons for batches.
- The upstream PR to madeby0203: a separate Outbox item for Casey's Go, never opened by the run.

## Done artifact
A merged PR on CaseyRo/ha-label-studio with green tests (CSV into a saved template, preview of every
label, one print run), checked on cc1:8099 with the fork running there; the upstream PR offered as a
separate Outbox item.

## Verdict
build. Riskiest assumption: the address list exists as a spreadsheet that exports CSV (open question in
the idea file: where the list lives; macOS Contacts exports vCard, not CSV). Cheapest test before
building the import: ask Casey where this year's card list lives, and take a real export as the test fixture.
