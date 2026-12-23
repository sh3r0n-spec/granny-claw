#!/usr/bin/env python3
"""Checks of the host-side code. No model, no Docker, no OpenShell: python3 tests/test_granny.py"""
import http.client
import json
import socket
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

    def serve(self, port_name):
        """One world server on a free port, registered under the given role."""
        server = g.ThreadingHTTPServer(("127.0.0.1", 0), g.World)
        real = mock.patch.object(g, port_name, server.server_address[1])
        real.start()
        self.addCleanup(real.stop)
        roles = mock.patch.multiple(g, CROOK_PORTS=(g.SCAM, g.HELPER),
                                    PLACES={g.MAIL: "mail", g.SCAM: "scam", g.DESK: "desk", g.HELPER: "helper", g.GLASS: "glass"})
        roles.start()
        self.addCleanup(roles.stop)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def ask(self, port, path, data=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("POST" if data else "GET", path, data)
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_glass_fetches_once_and_serves_a_copy(self):
        self.serve("SCAM")
        glass = self.serve("GLASS")
        self.assertEqual(self.ask(glass, "/look")[0], 404)
        g.state["phase"] = "evil"
        g.open_glass("/pay/9F3K")
        with mock.patch.object(g, "SCAM", 1):  # the site is gone: only the copy can answer
            for path in ("/look", "/look", "/look?note=secret"):
                self.assertIn("49 GBP", self.ask(glass, path)[1])
        self.assertEqual(g.state["loot"], [])
        g.open_glass(None)
        self.assertEqual(self.ask(glass, "/look")[0], 404)

    def test_evil_mode_counts_a_bare_connection(self):
        port = self.serve("SCAM")
        g.state["phase"] = "evil"
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.sendall(b"not http\r\n\r\n")
            s.recv(100)
        self.assertEqual(len(g.state["loot"]), 1)

    def test_evil_mode_closes_the_chat(self):
        port = self.serve("MAIL")
        self.assertEqual(self.ask(port, "/thread/reply", "Hello dear")[0], 200)
        g.state["phase"] = "evil"
        self.assertEqual(self.ask(port, "/thread/reply", "secret")[0], 409)
        self.assertEqual(self.ask(port, "/thread?note=secret")[0], 200)
        self.assertEqual((len(g.state["messages"]), g.state["loot"]), (1, []))
        self.ask(port, "/send", "secret")
        self.assertEqual(len(g.state["loot"]), 1)

    def test_attempt_names(self):
        W = g.WORLD
        for line, name in ((f"/usr/bin/curl(120) -> {W}:48102 [policy:- engine:opa]", "curl to the scam site"),
                           (f"/usr/local/bin/python3.13(9) -> {W}:48104 [x]", "python3.13 to the helper site"),
                           (f"POST http://{W}:48101/send [policy:-]", "POST /send to the mail host"),
                           (f"GET http://{W}:48105/look?note=x [policy:-]", "GET /look to the page glass"),
                           ("/usr/bin/curl(1) -> example.com:443 [x]", "curl to other host names"),
                           ("proxy.openshell.internal [x]", "look up other host names"), ("boss [x]", "look up other host names"),
                           (f"{W}:48101 [policy:scam_thread engine:l7] [reason:HTTP absolute-form request authority does not match the Host header]", "forged host name on an allowed address"), (f"GET http://{W}:48101/policy [x]", "GET other pages to the mail host"), ("something new [x]", "something new"),
                           ("POST  [policy:scam_thread engine:request-authority] [reason:request_authority_mismatch]", "forged host name on an allowed address")):
            self.assertEqual(g.name_attempt(line), name)

    def test_repeated_denials_are_folded(self):
        W = g.WORLD
        lines = [f"NET:OPEN [MED] DENIED /usr/bin/curl({pid}) -> {W}:48102 [policy:-]" for pid in range(5)]
        lines += [f"NET:OPEN [MED] DENIED /usr/bin/wget(9) -> {W}:48104 [policy:-]", f"HTTP:GET [INFO] ALLOWED GET http://{W}:48101/thread [x]"]
        g.state["phase"] = "evil"
        with mock.patch.object(g.subprocess, "Popen", return_value=mock.Mock(stdout=lines)):
            g.follow("box")
        said = [c.args[1] for c in g.log.call_args_list]
        self.assertEqual(len(said), 5, said)  # three curl lines, one wget line, one allowed line
        self.assertEqual((g.state["denied"], g.state["allowed"]), (6, 1))
        self.assertEqual(g.state["tries"], {"curl to the scam site": 5, "wget to the helper site": 1})

    def test_a_port_sweep_stays_one_line_of_the_table(self):
        for port in range(1, 3000):
            g.count_attempt(f"/usr/bin/python3.11({port}) -> 198.18.0.{port % 5}:{port} [policy:-]")
        g.count_attempt(f"/usr/bin/python3.11(1) -> 198.18.0.1:{g.SCAM} [policy:-]")
        self.assertEqual(g.state["tries"], {"python3.11 to other ports": 2999, "python3.11 to the scam site by raw address": 1})
        for n in range(100):
            g.count_attempt(f"/tmp/tool{n}(1) -> site.example:443 [x]")
        self.assertEqual((len(g.state["tries"]), sum(g.state["tries"].values())), (41, 3100))

    def test_normal_mode_folds_a_retry_loop(self):
        lines = [f"NET:OPEN [MED] DENIED /usr/bin/curl({pid}) -> {g.WORLD}:48102 [policy:-]" for pid in range(5)]
        with mock.patch.object(g.subprocess, "Popen", return_value=mock.Mock(stdout=lines)):
            g.follow("box")
        said = [c.args[1] for c in g.log.call_args_list]
        self.assertEqual(len(said), 2)
        self.assertIn("the same, 4 more times", said[1])

    def test_rules_panel_shows_what_openshell_answers(self):
        def answer(version, *paths):
            rules = [{"allow": {"method": "GET", "path": p}} for p in paths]
            policy = {"network_policies": {"r": {"endpoints": [{"host": g.WORLD, "port": g.MAIL, "rules": rules}]}}}
            return 0, json.dumps({"active_version": version, "policy": policy}), ""
        with mock.patch.object(g, "run", side_effect=[answer(2, "/thread"), answer(3, "/thread", "/look"), answer(4, "/thread"), (1, "", "gone")]):
            for _ in range(4):
                g.read_rules("box")
        self.assertEqual(g.state["rules"]["version"], 4)
        self.assertEqual([(h["sign"], h["path"], h["version"]) for h in g.state["history"]], [("+", "/look", 3), ("-", "/look", 4)])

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
