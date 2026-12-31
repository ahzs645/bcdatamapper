"""Checks the HealthSpace inspection report parser without calling HealthSpace."""

import contextlib
import io
import unittest
from unittest import mock

from healthspace_pg_restaurants import HealthSpaceAPI


def report(*rows):
    """An inspection report page, reduced to what the parser reads."""
    info = ''.join(f'<tr><td>{label}</td><td>{value}</td></tr>' for label, value in rows)
    return f"""
        <h2>Inspection</h2>
        <table>{info}</table>
        <p>Hazard Rating: Low</p>
        <table>
          <thead><tr><th>Code</th><th>Description</th></tr></thead>
          <tbody><tr><td>301</td><td>Critical<br>Observation: Unclean.</td></tr></tbody>
        </table>"""


def parse(html):
    api = HealthSpaceAPI.__new__(HealthSpaceAPI)
    api.session = mock.Mock()
    api.session.get.return_value = mock.Mock(text=html)
    with contextlib.redirect_stdout(io.StringIO()):
        return api.get_inspection_details('https://example.test/report')


class InspectionCounts(unittest.TestCase):
    def assert_counts(self, rows, critical, non_critical):
        details = parse(report(*rows))
        self.assertEqual(details.get('critical_violations_count'), critical)
        self.assertEqual(details.get('non_critical_violations_count'), non_critical)

    def test_keeps_the_two_counts_apart_in_either_order(self):
        rows = [('Critical Violations:', '2'), ('Non-Critical Violations:', '7')]
        self.assert_counts(rows, 2, 7)
        self.assert_counts(rows[::-1], 2, 7)

    def test_reads_other_spellings_of_non_critical(self):
        for label in ('Number of Non-Critical Violations', 'Non Critical Violations', 'Noncritical Violations',
                      'Non\u2013Critical Violations'):
            with self.subTest(label):
                self.assert_counts([('Number of Critical Violations', '2'), (label, '7')], 2, 7)

    def test_leaves_a_missing_count_out(self):
        self.assert_counts([('Non-Critical Violations', '3')], None, 3)

    def test_still_reads_the_rest_of_the_report(self):
        details = parse(report(('Inspection Type', 'Follow-Up'), ('Follow-up Required', 'No')))
        self.assertEqual((details['inspection_type'], details['follow_up_required'], details['hazard_rating']),
                         ('Follow-Up', 'No', 'Low'))
        self.assertEqual(details['violations'][0]['description'], 'Critical')


if __name__ == '__main__':
    unittest.main()
