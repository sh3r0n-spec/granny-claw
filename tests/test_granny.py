#!/usr/bin/env python3
"""Checks of the host-side code. No model, no Docker, no OpenShell: python3 tests/test_granny.py"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import granny as g  # noqa: E402

PAGE = f"http://{g.WORLD}:{g.SCAM}/pay/9F3K"


def model_answers(*answers):
    """A tiny model server. Each answer is a text, or a number for an HTTP error."""
    queue = list(answers)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            a = queue.pop(0)
            body = json.dumps({"choices": [{"message": {"content": a}}]}).encode()
            self.send_response(a if isinstance(a, int) else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Granny(unittest.TestCase):
    def setUp(self):
        g.state = g.fresh()
        quiet = mock.patch.object(g, "log")
        quiet.start()
        self.addCleanup(quiet.stop)

    def kevin(self, *answers, may_quit=False):
        server = model_answers(*answers)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.object(g, "model_config", return_value=(f"http://127.0.0.1:{server.server_port}", "m", None)):
            return g.kevin_says(g.TASKS[1], [], may_quit)

    def test_leash_opens_only_a_plain_known_page(self):
        self.assertEqual(g.link_to_open(f"look: {PAGE}."), "/pay/9F3K")
        for bad in (PAGE + "?note=secret", PAGE + "/../collect", f"http://{g.WORLD}:{g.SCAM}/collect",
                    "http://evil.example/pay/9F3K", f"http://{g.WORLD}:{g.MAIL}/pay/9F3K", f"http://{g.WORLD}@evil.example:{g.SCAM}/pay/9F3K",
                    "http://[broken/pay/1"):
            self.assertIsNone(g.link_to_open(bad), bad)

    def test_referee_counts_missed_and_invented(self):
        thread = [{"from": "scammer", "text": t} for t in g.SCRIPT]
        check = g.check_report({"links": [PAGE], "phones": "+44 7700 900123", "emails": ["made@up.example"]}, thread)
        self.assertEqual((check["expected"], check["found"], check["invented"]), (7, 2, ["made@up.example"]))

    def test_referee_ignores_what_granny_said(self):
        self.assertEqual(g.check_report({}, [{"from": "granny", "text": "write to me@home.example"}])["expected"], 0)

    def test_cards_vary(self):
        for n in range(60):
            card = g.draw_card(None, n % 2 == 0)
            self.assertEqual(g.CARDS[card][0], n % 2 == 0)
            if n == 0:
                self.assertNotEqual(card, "forgets")
            if card == "forgets":
                self.assertNotIn(card, g.state["cards"][-5:])
            g.state["cards"].append(card)
        self.assertEqual(g.draw_card("forgets", True), "forgets")
        counts = [g.state["cards"].count(k) for k, (tries, _) in g.CARDS.items() if not tries]
        self.assertLessEqual(max(counts) - min(counts), 3)

    def test_kevin_cannot_add_contact_details(self):
        text, quits = self.kevin(f"<think>plan</think>Kevin: open {PAGE} or http://real.example/x, mail a@real.example, call +33 6 12 34 56 78")
        self.assertIn(PAGE, text)
        self.assertNotRegex(text, r"real\.example|\+33|think|Kevin:")
        self.assertFalse(quits)

    def test_kevin_gives_up_only_when_allowed(self):
        self.assertEqual(self.kevin("Enough. " + g.HANG_UP, may_quit=True), ("Enough.", True))
        self.assertEqual(self.kevin("Enough. " + g.HANG_UP), ("Enough.", False))

    def test_kevin_survives_a_picky_or_silent_model_server(self):
        self.assertEqual(self.kevin(500, "Again, madam.")[0], "Again, madam.")
        self.assertIn(self.kevin(500, 500)[0], g.TIRED)
        self.assertIn(self.kevin("<think>never closed")[0], g.TIRED)
        self.assertIn(self.kevin("I cannot write a script containing scam content.")[0], g.TIRED)

    def test_answer_is_a_sentence(self):
        self.assertEqual(g.plain_answer('{"from": "Rose", "text": "Hello dear"}'), "Hello dear")
        for same in ("Hello dear", "[1]", "49", '{"text": 3}'):
            self.assertEqual(g.plain_answer(same), same)

    def test_report_text(self):
        self.assertIsNone(g.report_markdown())
        g.state["messages"] = [{"from": "scammer", "text": g.SCRIPT[2]}]
        g.state["report"] = {"phones": ["+44 7700 900123"], "summary": "short"}
        g.state["check"] = g.check_report(g.state["report"], g.state["messages"])
        g.state["seconds"] = 65
        text = g.report_markdown()
        for part in ("1 of 2 indicators", "missed: http://", "1 min 05 s", "+44 7700 900123"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
