# Acknowledgement data

`output/acknowledgement/` holds what is known about First Nations and peoples in British Columbia. It is
the one place to correct a Nation's name, spelling, language, website or acknowledgement wording:

- **PGMaps** reads it through its `vendor/bcdatamapper` submodule (`/dev/acknowledgement`).
- **PofBC** keeps a pinned copy of two of the files (`research/first-nations/registry`) and adds the logos.

| File | Holds |
| --- | --- |
| `nation-registry.json` | Nations and peoples, one to a line. Edited by hand. |
| `federal-first-nations.json` | Each First Nation's federal name and tribal councils, by band number. Copied from Indigenous Services Canada, Open Government Licence – Canada. |
| `relationship-graph.json` | Places, and which Nations are named for them. Edited by hand. |
| `fpcc-language-map.json` | First Peoples' Cultural Council languages and the peoples who speak them. |

## A registry entry

| Field | Meaning |
| --- | --- |
| `id` | Permanent. Both sites link by it, and PofBC files logos under it. Correct a name freely; never change or reuse an id. |
| `canonical` | The name shown. Use the Nation's own spelling. |
| `kind` | `nation` or `people-group`. |
| `government` | `first-nation` (has a `bandNumber`) or `nation-government` (the Haida Nation, the Nisg̱a'a Nation). PofBC lists the entries that have one. Peoples and alliances have none. |
| `bandNumber` | The federal number. Match other datasets by it, not by name: the Province's community layer calls both Liard First Nation (502) and Daylu Dena Council (1059) "Liard First Nation". |
| `partOf` | The `id` of the national government a village belongs to. |
| `treaty` | A modern treaty and the date it took effect. |
| `graphNationId` | Set when the Nation is in the relationship graph. Always the same as `id`, and the graph's `preferredName` is the same as `canonical`. |
| `aliases` | Other names it is listed under. |
| `article` | Reads with "the" in a sentence. |
| `website` | The Nation's own site. Open it first: some addresses on official lists now lead to casinos and lenders. Leave it out when there is none. |
| `language` | Several are separated by `; `. |
| `guidance` | The Nation's exact words about acknowledging its territory, each with its page. |

Do not copy rows from the Province's First Nation Community Locations or Treaty Lands layers into these
files: they are published as Access Only.

## Making a correction

1. Edit the entry's line and run `npm run test:nation-registry`.
2. Merge to `main`.
3. PGMaps: move the `vendor/bcdatamapper` pointer.
4. PofBC: run `npm run sync:first-nations`.

A new First Nation also needs a line in PofBC's logo research, even if only to say none was found.
