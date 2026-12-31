# BC commuting flows, 2021 Census

Where BC residents work, census subdivision (municipality, electoral area or reserve) to census
subdivision, from Statistics Canada table
[98-10-0459-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810045901). The universe is
the employed labour force aged 15 and over in private households with a usual place of work, so
people who work from home, have no fixed workplace or work abroad aren't in it. Counts are randomly
rounded to multiples of 5 and flows under 5 read as 0. Statistics Canada Open Licence.

```bash
python3 -I build.py            # downloads the table (about 290 MB) into tmp/ once
python3 -I build.py path/to/98100459-eng.zip
```

`output/bc-csd-commuting-flows-2021.json` (about 280 KB):

| key | contents |
| --- | --- |
| `csds` | `{csduid: [name, type]}` for every CSD named as a residence or a workplace (workplaces outside BC included) |
| `flows` | `[residence csduid, work csduid, workers]` for every flow over 0 from a BC CSD |
| `daCsd` | `{dauid: csduid}` for the 7,848 2021 DAs, from the DB crosswalk, so a DA map can look its CSD up |

2021 numbers: 4,174 flows from 500 BC CSDs, 1.48 million workers. PGMaps syncs it to
`/data/commuting/` and the Index Lab's compare lens uses it ("Where residents work" and "Where
workers live").

Commuting is per CSD, not per DA: on a DA map every DA of a CSD gets the CSD's share, so inside
one city (Prince George's DAs are nearly all in one CSD) the map is one colour. It is useful at
CSD level or across a region.
