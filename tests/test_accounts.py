import unittest

from core.accounts import normalize_email, valid_email


class EmailValidationTest(unittest.TestCase):
    def test_accepts_existing_email_formats_and_length_limits(self):
        emails = (
            ' Nome.Sobrenome+tag@EXEMPLO.COM.BR ',
            'cadastro@sub-dominio.example',
            'a' * 64 + '@' + '.'.join(('b' * 63, 'c' * 63, 'd' * 61)),
        )
        for email in emails:
            with self.subTest(email=email):
                self.assertTrue(valid_email(normalize_email(email)))

    def test_rejects_invalid_labels_separators_and_lengths(self):
        emails = (
            'user',
            'user@localhost',
            'user@site..test',
            'user@-site.test',
            'user@site-.test',
            'user@site_test.example',
            'user@site@test.example',
            'user@site.test.',
            'user@café.example',
            'nome..sobrenome@site.test',
            '.nome@site.test',
            'nome.@site.test',
            'a' * 65 + '@site.test',
            'a' * 64 + '@' + '.'.join(('b' * 63, 'c' * 63, 'd' * 62)),
        )
        for email in emails:
            with self.subTest(email=email):
                self.assertFalse(valid_email(email))
