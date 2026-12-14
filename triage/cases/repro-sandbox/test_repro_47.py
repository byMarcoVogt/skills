import unittest

from textstats import count_words


class Repro47(unittest.TestCase):
    # Reproduces byMarcoVogt/skills#47. The fix removes this expected-failure marker.
    @unittest.expectedFailure
    def test_repro_47(self):
        self.assertEqual(count_words("a  b"), 2)


if __name__ == "__main__":
    unittest.main()
