import unittest

from textstats import count_words


class CountWords(unittest.TestCase):
    def test_two_words(self):
        self.assertEqual(count_words("a b"), 2)

    def test_one_word(self):
        self.assertEqual(count_words("word"), 1)

    def test_empty(self):
        self.assertEqual(count_words(""), 0)


if __name__ == "__main__":
    unittest.main()
