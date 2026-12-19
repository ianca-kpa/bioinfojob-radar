import unittest
from unittest.mock import patch

import fetch_jobs


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.body.encode("utf-8")


class FetchUCPHVacancyTests(unittest.TestCase):
    def test_matches_domain_terms_in_listing_context_and_deduplicates(self):
        page = """
        <article>
          <a href="/show-vacancy?id=123">Research Associate</a>
          <p>Research in bioinformatics and multi-omics.</p>
        </article>
        <article>
          <a href="/show-vacancy?id=123">Research Associate</a>
        </article>
        """
        with patch(
            "fetch_jobs.urllib.request.urlopen",
            return_value=FakeResponse(page),
        ):
            jobs = fetch_jobs.fetch_ucph_vacancies()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Research Associate")
        self.assertEqual(jobs[0]["country"], "Copenhaga (Dinamarca)")
        self.assertEqual(jobs[0]["link"], "https://employment.ku.dk/show-vacancy?id=123")
        self.assertIn("bioinformatics", jobs[0]["description"])


if __name__ == "__main__":
    unittest.main()
