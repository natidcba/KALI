import json
import unittest
from unittest.mock import patch

from kali_control_plane.ai import GroqProvider, ProviderUnavailable


class _Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.payload[:limit]


class GroqProviderTests(unittest.TestCase):
    def test_openai_compatible_request_and_response(self):
        reply = '{"reply":"Hello","actions":[]}'
        payload = {"choices": [{"message": {"content": reply}}]}
        messages = [{"role": "system", "content": "system"}, {"role": "user", "content": "hello"}]
        provider = GroqProvider("test-secret", model="test-model")

        with patch("urllib.request.urlopen", return_value=_Response(payload)) as mocked:
            result = provider.complete(messages)

        self.assertEqual(result, reply)
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")
        body = json.loads(request.data)
        self.assertEqual(body["model"], "test-model")
        self.assertEqual(body["messages"], messages)
        self.assertEqual(body["response_format"], {"type": "json_object"})

    def test_bad_endpoint_or_missing_key_rejected(self):
        with self.assertRaises(ValueError):
            GroqProvider("", model="test")
        with self.assertRaises(ValueError):
            GroqProvider("secret", endpoint="http://not-https.example")

    def test_unexpected_response_is_provider_unavailable(self):
        with patch("urllib.request.urlopen", return_value=_Response({"bad": "shape"})):
            with self.assertRaises(ProviderUnavailable):
                GroqProvider("test-secret").complete([{"role": "user", "content": "hello"}])


if __name__ == "__main__":
    unittest.main()
