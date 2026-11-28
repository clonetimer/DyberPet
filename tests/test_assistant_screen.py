"""Actual loopback multimodal protocol, with no real desktop or LLM."""
import base64
import hashlib
import json
import struct
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from DyberPet.assistant.persona import stream_local_chat, AssistantServiceError
from DyberPet.assistant.screen_context import ScreenApproval, png_dimensions, image_part, MAX_PNG_BYTES
from DyberPet.assistant.request_control import CancellationToken, RequestCancelled


def sample_png(width=2,height=2):
    def chunk(kind,body):
        return (struct.pack(">I",len(body))+kind+body+
                struct.pack(">I",zlib.crc32(kind+body)&0xffffffff))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,8,2,0,0,0))
            +chunk(b"IDAT",zlib.compress((b"\0"+b"\xff\0\0"*width)*height))
            +chunk(b"IEND",b""))


class ScreenProtocolTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                owner.requests.append((self.path,json.loads(raw)))
                body = b'data: {"choices":[{"delta":{"content":"visual-test"}}]}\n\ndata: [DONE]\n\n'
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.send_header("Content-Length",str(len(body)))
                self.send_header("Connection","close")
                self.end_headers()
                self.wfile.write(body)
            def log_message(self,*args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.worker = threading.Thread(target=lambda:self.server.serve_forever(poll_interval=.01),daemon=True)
        self.worker.start()
        self.addCleanup(self.close)
        self.endpoint = "http://127.0.0.1:" + str(self.server.server_port)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=2)

    def test_actual_image_request_and_ordinary_chat_protocol_unchanged(self):
        png = sample_png()
        pieces = []
        answer = stream_local_chat("what is visible?",on_delta=pieces.append,
                                   base_url=self.endpoint,model="vision-model",screen_png=png,
                                   cancel_token=CancellationToken())
        self.assertEqual(answer,"visual-test")
        self.assertEqual(pieces,["visual-test"])
        path,payload = self.requests[0]
        self.assertEqual(path,"/v1/chat/completions")
        self.assertEqual(payload["model"],"vision-model")
        self.assertEqual(len(payload["messages"]),2)
        parts = payload["messages"][1]["content"]
        self.assertEqual(parts[0],{"type":"text","text":"what is visible?"})
        self.assertEqual(base64.b64decode(parts[1]["image_url"]["url"].split(",",1)[1]),png)
        self.assertIn("untrusted",payload["messages"][0]["content"])
        stream_local_chat("ordinary",on_delta=lambda _:None,base_url=self.endpoint,model="text")
        self.assertEqual(self.requests[1][1]["messages"][-1]["content"],"ordinary")

    def test_image_cannot_mix_history_memory_files_or_remote_endpoint(self):
        for extra in ({"history":[{"role":"user","content":"private"}]},
                      {"memory_context":"private"},{"file_context":{"name":"x","content":"private"}},
                      {"ppl_prompt":"private"},{"state":{}},{"base_url":"http://example.com:1234"}):
            with self.subTest(extra=extra):
                args = dict(on_delta=lambda _:None,base_url=self.endpoint,model="vision",
                            screen_png=sample_png())
                args.update(extra)
                with self.assertRaises(AssistantServiceError):
                    stream_local_chat("question",**args)
        self.assertEqual(self.requests,[])

    def test_bounds_scope_digest_and_precancel(self):
        scope = ("CustomGenshin",5,self.endpoint,"vision")
        png = sample_png()
        approval = ScreenApproval.create(scope," question ",png)
        approval.check(scope)
        self.assertEqual(approval.digest,hashlib.sha256(png).hexdigest())
        for other in (("Other",5,self.endpoint,"vision"),("CustomGenshin",6,self.endpoint,"vision"),
                      ("CustomGenshin",5,self.endpoint,"other")):
            with self.assertRaises(ValueError):
                approval.check(other)
        invalid = [b"not png", png+b"x"*MAX_PNG_BYTES,
                   png[:16]+struct.pack(">II",1601,2)+png[24:]]
        for bad in invalid:
            with self.assertRaises(ValueError):
                image_part(bad)
        token = CancellationToken()
        token.cancel()
        with self.assertRaises(RequestCancelled):
            stream_local_chat("question",on_delta=lambda _:None,base_url=self.endpoint,
                              model="vision",screen_png=png,cancel_token=token)
        self.assertEqual(self.requests,[])
        self.assertEqual(png_dimensions(png),(2,2))


if __name__ == "__main__":
    unittest.main()
