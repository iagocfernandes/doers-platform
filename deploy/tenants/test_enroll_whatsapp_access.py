import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('enroll',Path(__file__).with_name('enroll_whatsapp_access.py'))
enroll=importlib.util.module_from_spec(spec);spec.loader.exec_module(enroll)


class EnrollmentTests(unittest.TestCase):
    def test_only_opt_in_changes_with_private_sentinel_preserved(self):
        before=b'PRIVATE_FIXTURE_KEY=never-print-this\nWHATSAPP_MODE=bot\nWHATSAPP_ALLOW_ALL_USERS=true\n'
        expected=before+b'DOERS_WHATSAPP_ACCESS_MANAGED=1\n'
        self.assertEqual(enroll.environment(before),expected)
        self.assertEqual(enroll.environment(expected),expected)

    def test_existing_flag_replaced_without_other_flags(self):
        self.assertEqual(enroll.environment(b'WHATSAPP_MODE=bot\nDOERS_WHATSAPP_ACCESS_MANAGED=0\n'),
            b'WHATSAPP_MODE=bot\nDOERS_WHATSAPP_ACCESS_MANAGED=1\n')

    def test_ambiguous_duplicate_refused(self):
        with self.assertRaises(ValueError):enroll.environment(b'DOERS_WHATSAPP_ACCESS_MANAGED=0\nDOERS_WHATSAPP_ACCESS_MANAGED=1\n')

    def test_final_newline_and_comments_preserved(self):
        self.assertEqual(enroll.environment(b'# Public comment\nSOME_FIXTURE=yes'),
            b'# Public comment\nSOME_FIXTURE=yes\nDOERS_WHATSAPP_ACCESS_MANAGED=1\n')


if __name__=='__main__':unittest.main()
