from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quantlab.etf_lab import dispatch, endpoint_report


class EndpointAccess(unittest.TestCase):
    def test_opt_in_and_no_request_paths(self):
        request = {"action":"endpoint_grid"}
        with self.assertRaises(ValueError):
            dispatch(SimpleNamespace(),request)
        studio = SimpleNamespace(endpoint_grid={"requests":494})
        with self.assertRaises(ValueError):
            dispatch(studio,dict(request,path="x"))
        self.assertEqual(dispatch(studio,request),studio.endpoint_grid)

    def test_reject_modified_report(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"report.json"
            path.write_text('{"requests":494}')
            with self.assertRaisesRegex(ValueError,"Changed endpoint"):
                endpoint_report(path)
