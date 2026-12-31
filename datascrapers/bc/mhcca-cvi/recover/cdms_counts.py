#!/usr/bin/env python3
"""Count the CDMS survey respondents behind the dashboard's perceived-anxiety score.

    python3 cdms_counts.py <CDMS-Data.csv> <out.csv>

CDMS-Data.csv is MHCCA's public survey download (https://mhcca.ca/s/CDMS-Data.csv). It
holds one row per respondent with a full postal code, so it is never committed: only
the per-FSA counts and means written here are. The dashboard's anxiety layer is the
mean Climate Change Anxiety Scale score (CCAS_scores) of the respondents in each FSA;
missing scores are coded "9999: Missing". Eleven respondents typed their FSA with a
letter for a digit (VOA, VIC) or swapped (VH3); the dashboard counted them in the FSA
they meant, and only with them merged do all 182 published means reproduce exactly.
"""

import csv
import sys
from collections import defaultdict


# Reviewed by hand: an FSA is letter-digit-letter, so these can only mean one code.
SWAPPED = {'VH3': 'V3H'}
DIGIT_FOR_LETTER = {'O': '0', 'I': '1'}


def fsa_of(value):
    fsa = value.strip().upper()
    fsa = SWAPPED.get(fsa, fsa)
    if len(fsa) == 3 and fsa[1] in DIGIT_FOR_LETTER:
        fsa = fsa[0] + DIGIT_FOR_LETTER[fsa[1]] + fsa[2]
    return fsa


def score(value):
    try:
        number = float(value)
    except ValueError:
        return None
    return None if number >= 9999 else number


def main(source, out):
    rows = defaultdict(int)
    scores = defaultdict(list)
    with open(source, encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            fsa = fsa_of(row['FSA'])
            rows[fsa] += 1
            value = score(row['CCAS_scores'])
            if value is not None:
                scores[fsa].append(value)
    with open(out, 'w', newline='') as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(['FSA', 'cdms_rows', 'ccas_respondents', 'ccas_mean'])
        for fsa in sorted(rows):
            values = scores[fsa]
            mean = f'{sum(values) / len(values):.6f}' if values else ''
            writer.writerow([fsa, rows[fsa], len(values), mean])
    print(f'{sum(rows.values())} respondents, {sum(len(v) for v in scores.values())} with a score, {len(rows)} FSAs -> {out}')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
