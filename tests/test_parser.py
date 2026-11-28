#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for chatgpt_share_to_txt.py — run with: python3 tests/test_parser.py"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chatgpt_share_to_txt import (  # noqa: E402
    NEG_INF,
    NEG_ZERO,
    NAN,
    POS_INF,
    UNDEFINED,
    TurboStreamDecoder,
    decode_js_string,
    decode_octane_value,
    detect_service,
    extract_claude_messages,
    extract_codex_messages,
    extract_gemini_messages,
    extract_messages,
    extract_octane_conversation,
    extract_stream_payloads,
    find_conversation,
    normalize_chatgpt_url,
    normalize_claude_url,
    normalize_codex_url,
    normalize_gemini_url,
    parse_dom_fallback,
    render_transcript,
    safe_filename,
    looks_like_dead_share,
)


class TestDetectService(unittest.TestCase):
    def test_chatgpt_share(self):
        self.assertEqual(detect_service("https://chatgpt.com/share/abc-123"), "chatgpt")

    def test_chatgpt_legacy(self):
        self.assertEqual(detect_service("https://chat.chatgpt.com/share/abc-123"), "chatgpt")

    def test_claude_share(self):
        self.assertEqual(detect_service("https://claude.ai/share/abc-123"), "claude")

    def test_gemini_share(self):
        self.assertEqual(detect_service("https://share.gemini.google/abc-123"), "gemini")
        self.assertEqual(detect_service("https://gemini.google.com/share/abc-123"), "gemini")
        self.assertEqual(detect_service("https://g.co/gemini/share/abc-123"), "gemini")

    def test_unknown(self):
        self.assertEqual(detect_service("https://example.com/share/abc-123"), "unknown")

    def test_codex_share(self):
        self.assertEqual(
            detect_service("https://chatgpt.com/s/cx_6ae6284146ac8191b2438ea8beb0487d"),
            "codex",
        )

    def test_codex_bare_id(self):
        self.assertEqual(
            detect_service("cx_6ae6284146ac8191b2438ea8beb0487d"), "codex"
        )

    def test_chatgpt_share_is_not_codex(self):
        self.assertEqual(
            detect_service("https://chatgpt.com/share/09b018fe-6f20-80a5-bbdb-5a963e1231ae"),
            "chatgpt",
        )


class TestNormalizeUrls(unittest.TestCase):
    def test_chatgpt_full_url(self):
        self.assertEqual(
            normalize_chatgpt_url("https://chatgpt.com/share/09b018fe-6f20-80a5-bbdb-5a963e1231ae"),
            "https://chatgpt.com/share/09b018fe-6f20-80a5-bbdb-5a963e1231ae",
        )

    def test_chatgpt_bare_id(self):
        self.assertEqual(
            normalize_chatgpt_url("09b018fe-6f20-80a5-bbdb-5a963e1231ae"),
            "https://chatgpt.com/share/09b018fe-6f20-80a5-bbdb-5a963e1231ae",
        )

    def test_chatgpt_invalid(self):
        with self.assertRaises(ValueError):
            normalize_chatgpt_url("not a url")

    def test_claude_full_url(self):
        self.assertEqual(
            normalize_claude_url("https://claude.ai/share/fbe3711d-104f-4478-b1da-d5875282a971"),
            "https://claude.ai/share/fbe3711d-104f-4478-b1da-d5875282a971",
        )

    def test_claude_bare_id(self):
        self.assertEqual(
            normalize_claude_url("fbe3711d-104f-4478-b1da-d5875282a971"),
            "https://claude.ai/share/fbe3711d-104f-4478-b1da-d5875282a971",
        )

    def test_claude_invalid(self):
        with self.assertRaises(ValueError):
            normalize_claude_url("not a url")

    def test_codex_full_url(self):
        self.assertEqual(
            normalize_codex_url(
                "https://chatgpt.com/s/cx_6ae6284146ac8191b2438ea8beb0487d"
            ),
            "https://chatgpt.com/s/cx_6ae6284146ac8191b2438ea8beb0487d",
        )

    def test_codex_bare_id(self):
        self.assertEqual(
            normalize_codex_url("cx_6ae6284146ac8191b2438ea8beb0487d"),
            "https://chatgpt.com/s/cx_6ae6284146ac8191b2438ea8beb0487d",
        )

    def test_codex_url_with_junk(self):
        self.assertEqual(
            normalize_codex_url(
                '"https://chatgpt.com/s/cx_6AE6284146AC8191B2438EA8BEB0487D?utm=x"'
            ),
            "https://chatgpt.com/s/cx_6ae6284146ac8191b2438ea8beb0487d",
        )

    def test_codex_invalid(self):
        with self.assertRaises(ValueError):
            normalize_codex_url("https://chatgpt.com/s/not-a-codex-id")


class TestOctaneDecoder(unittest.TestCase):
    def test_primitive_values(self):
        self.assertEqual(decode_octane_value(["string", "hello"]), "hello")
        self.assertEqual(decode_octane_value(["number", 42]), 42)
        self.assertEqual(decode_octane_value(["boolean", True]), True)
        self.assertIsNone(decode_octane_value(["null"]))

    def test_nested_object_and_array(self):
        val = ["object", [
            ["title", ["string", "My Chat"]],
            ["items", ["array", [["string", "one"], ["number", 2]]]]
        ]]
        self.assertEqual(decode_octane_value(val), {
            "title": "My Chat",
            "items": ["one", 2]
        })

    def test_extract_octane_conversation(self):
        html = """
        <html><head><title>ChatGPT - Test Chat</title></head>
        <body><script>
        {"version":1,"scopes":[{"entries":[{"key":"conversation-state","value":["object",[["messages",["array",[["object",[["role",["string","user"]],["content",["string","Hello"]]]],["object",[["role",["string","assistant"]],["content",["string","Hi there!"]]]]]]]]]}]}]}
        </script></body></html>
        """
        conv, msgs = extract_octane_conversation(html)
        self.assertIsNotNone(conv)
        self.assertEqual(conv["title"], "Test Chat")
        self.assertIsNotNone(msgs)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[0]["text"], "Hello")
        self.assertEqual(msgs[1]["role"], "assistant")
        self.assertEqual(msgs[1]["text"], "Hi there!")


class TestGemini(unittest.TestCase):
    def test_extract_messages(self):
        raw = {
            "data": [
                [None, [
                    [None, None, ["User prompt 1"], [[[None, "Gemini reply 1"]]]],
                    [None, None, ["User prompt 2"], [[[None, "Gemini reply 2"]]]],
                ]]
            ],
            "title": "Gemini Chat",
            "model": "gemini-1.5-pro",
        }
        msgs = extract_gemini_messages(raw)
        self.assertEqual(len(msgs), 4)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[0]["text"], "User prompt 1")
        self.assertEqual(msgs[1]["role"], "assistant")
        self.assertEqual(msgs[1]["text"], "Gemini reply 1")
        self.assertEqual(msgs[1]["model"], "gemini-1.5-pro")

    def test_render_gemini(self):
        msgs = [
            {"role": "user", "text": "Hi", "model": ""},
            {"role": "assistant", "text": "Hello from Gemini", "model": "gemini-pro"},
        ]
        out = render_transcript({"title": "Test Gemini"}, msgs, "https://share.gemini.google/123", "gemini")
        self.assertIn("Gemini Conversation Transcript", out)
        self.assertIn("Gemini (gemini-pro)", out)
        self.assertIn("Hello from Gemini", out)


class TestDecodeJsString(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(decode_js_string('"hello"'), "hello")

    def test_escapes(self):
        self.assertEqual(decode_js_string(r'"a\nb\tc"'), "a\nb\tc")

    def test_unicode_escape(self):
        self.assertEqual(decode_js_string(r'"A\u0644"'), "A\u0644")

    def test_surrogate_pair(self):
        self.assertEqual(decode_js_string(r'"\ud83d\ude00"'), "\U0001f600")

    def test_escaped_quote(self):
        self.assertEqual(decode_js_string(r'"say \"hi\""'), 'say "hi"')


class TestTurboStream(unittest.TestCase):
    """Tests encode the real turbo-stream v2 wire format as shipped by
    chatgpt.com/share (verified against a live page): the first enqueue
    payload is ONE JSON array holding the entire value table (row i =
    arr[i], row 0 = root). Ints inside containers are row indices; object
    keys "_N" point at the row holding the key."""

    def test_simple_mapping(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([{"_1": 2}, "title", "T"]))
        root = d.decode()
        self.assertEqual(root, {"title": "T"})

    def test_sentinels(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([
            {"_1": 2},
            "k",
            [None, NAN, POS_INF, NEG_INF, NEG_ZERO, UNDEFINED],
        ]))
        root = d.decode()
        values = root["k"]
        self.assertIsNone(values[0])
        self.assertTrue(values[1] != values[1])  # NaN
        self.assertEqual(values[2], float("inf"))
        self.assertEqual(values[3], float("-inf"))
        self.assertEqual(values[4], 0.0)
        self.assertEqual(str(values[4]), "-0.0")
        self.assertIsNone(values[5])

    def test_nested_rows(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([
            {"_2": 3},
            "unused",
            "a",
            {"_4": 5},
            "b",
            "v",
        ]))
        root = d.decode()
        self.assertEqual(root, {"a": {"b": "v"}})

    def test_bigint(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([
            {"_2": 1},
            ["B", "100000000000000000000"],
            "n",
        ]))
        root = d.decode()
        self.assertEqual(root["n"], 100000000000000000000)

    def test_array_of_rows(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([[1, 2], "x", "y"]))
        root = d.decode()
        self.assertEqual(root, ["x", "y"])

    def test_second_table_extends(self):
        d = TurboStreamDecoder()
        d.feed(json.dumps([{"_1": 2}, "k", "v1"]))
        d.feed(json.dumps([{"_1": 2}, "k", "v2"]))
        root = d.decode()
        self.assertEqual(root, {"k": "v2"})


class TestFindConversation(unittest.TestCase):
    def test_finds_by_nodes(self):
        conv = {"title": "T", "nodes": [{"message": {"role": "user"}}]}
        root = {"loaderData": {"conv": conv}}
        self.assertIs(find_conversation(root), conv)

    def test_none_when_absent(self):
        self.assertIsNone(find_conversation({"loaderData": {}}))


class TestExtractMessages(unittest.TestCase):
    def _conv(self, msgs):
        return {
            "title": "T",
            "nodes": [
                {"message": m, "children": []} for m in msgs
            ],
        }

    def test_flat(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "user"}, "content": {"content_type": "text", "parts": ["Hello"]}},
            {"id": "2", "author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["Hi!"]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[0]["text"], "Hello")
        self.assertEqual(msgs[1]["role"], "assistant")

    def test_skips_empty_and_non_user_visible(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "system"}, "content": {"parts": ["sys"]}},
            {"id": "2", "author": {"role": "user"}, "content": {"parts": ["Q"]}},
            {"id": "3", "author": {"role": "assistant"}, "content": {"parts": ["A"]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant"])

    def test_multimodal(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "user"}, "content": {"content_type": "text", "parts": [
                "look:", {"content_type": "image", "name": "cat.png"},
            ]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual(msgs[0]["text"], "look:\n[Image cat.png]")

    def test_reasoning_skipped(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "assistant"}, "content": {"parts": [
                {"content_type": "reasoning_recap", "text": "thinking..."},
                {"content_type": "text", "parts": ["Answer"]},
            ]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual(msgs[0]["text"], "Answer")

    def test_tool_messages_skipped(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "tool"}, "content": {"parts": ["raw output"]}},
            {"id": "2", "author": {"role": "assistant"}, "content": {"parts": ["A"]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual([m["role"] for m in msgs], ["assistant"])

    def test_empty_message_skipped(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "user"}, "content": {"parts": [""]}},
            {"id": "2", "author": {"role": "assistant"}, "content": {"parts": ["A"]}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual(len(msgs), 1)

    def test_model_slug(self):
        conv = self._conv([
            {"id": "1", "author": {"role": "assistant"}, "content": {"parts": ["A"]},
             "metadata": {"model_slug": "gpt-5"}},
        ])
        msgs = extract_messages(conv)
        self.assertEqual(msgs[0]["model"], "gpt-5")


class TestExtractClaudeMessages(unittest.TestCase):
    def test_basic(self):
        snapshot = {
            "snapshot_name": "Test Chat",
            "chat_messages": [
                {"sender": "human", "content": [{"type": "text", "text": "Hello"}]},
                {"sender": "assistant", "content": [{"type": "text", "text": "Hi there!"}]},
            ],
        }
        msgs = extract_claude_messages(snapshot)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[0]["text"], "Hello")
        self.assertEqual(msgs[1]["role"], "assistant")
        self.assertEqual(msgs[1]["text"], "Hi there!")

    def test_skips_empty(self):
        snapshot = {
            "chat_messages": [
                {"sender": "human", "content": [{"type": "text", "text": ""}]},
                {"sender": "assistant", "content": [{"type": "text", "text": "Response"}]},
            ],
        }
        msgs = extract_claude_messages(snapshot)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["text"], "Response")

    def test_tool_use(self):
        snapshot = {
            "chat_messages": [
                {"sender": "human", "content": [{"type": "text", "text": "Search for X"}]},
                {"sender": "assistant", "content": [
                    {"type": "tool_use", "name": "web_search"},
                    {"type": "text", "text": "Here are the results"},
                ]},
            ],
        }
        msgs = extract_claude_messages(snapshot)
        self.assertEqual(len(msgs), 2)
        self.assertIn("[Tool: web_search]", msgs[1]["text"])
        self.assertIn("Here are the results", msgs[1]["text"])

    def test_multiple_text_blocks(self):
        snapshot = {
            "chat_messages": [
                {"sender": "assistant", "content": [
                    {"type": "text", "text": "Part 1"},
                    {"type": "text", "text": "Part 2"},
                ]},
            ],
        }
        msgs = extract_claude_messages(snapshot)
        self.assertEqual(len(msgs), 1)
        self.assertIn("Part 1", msgs[0]["text"])
        self.assertIn("Part 2", msgs[0]["text"])


class TestExtractCodexMessages(unittest.TestCase):
    def _thread(self, items, title="T"):
        return {"title": title, "turns": [{"items": items}]}

    def test_basic_turn(self):
        thread = self._thread([
            {"type": "userMessage", "content": [{"type": "text", "text": "Hello"}]},
            {"type": "agentMessage", "text": "Hi there!"},
        ])
        msgs = extract_codex_messages(thread)
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant"])
        self.assertEqual(msgs[0]["text"], "Hello")
        self.assertEqual(msgs[1]["text"], "Hi there!")

    def test_reasoning_skipped(self):
        thread = self._thread([
            {"type": "reasoning", "summary": "**thinking**"},
            {"type": "agentMessage", "text": "Answer"},
        ])
        msgs = extract_codex_messages(thread)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["text"], "Answer")

    def test_multiple_turns_keep_order(self):
        thread = {
            "turns": [
                {"items": [{"type": "userMessage", "content": [{"type": "text", "text": "Q1"}]}]},
                {"items": [{"type": "agentMessage", "text": "A1"}]},
                {"items": [{"type": "userMessage", "content": [{"type": "text", "text": "Q2"}]}]},
            ]
        }
        msgs = extract_codex_messages(thread)
        self.assertEqual([m["text"] for m in msgs], ["Q1", "A1", "Q2"])

    def test_file_change_summary(self):
        thread = self._thread([
            {
                "type": "fileChange",
                "status": "completed",
                "changes": [{"path": "a.tsx", "diff": "+one\n-two\n+three"}],
            },
        ])
        msgs = extract_codex_messages(thread)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["label"], "Codex (files)")
        self.assertIn("a.tsx", msgs[0]["text"])
        self.assertIn("+2 -1", msgs[0]["text"])

    def test_image_generation_marker(self):
        thread = self._thread([
            {
                "type": "imageGeneration",
                "status": "completed",
                "result": "codex:shared-asset/asset-1",
            },
        ])
        msgs = extract_codex_messages(thread)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["label"], "Codex (image)")
        self.assertIn("asset-1", msgs[0]["text"])

    def test_html_entities_unescaped(self):
        thread = self._thread([
            {"type": "agentMessage", "text": "hello&#x20;world"},
        ])
        self.assertEqual(extract_codex_messages(thread)[0]["text"], "hello world")

    def test_empty_items_skipped(self):
        thread = self._thread([
            {"type": "userMessage", "content": [{"type": "text", "text": "  "}]},
            {"type": "agentMessage", "text": ""},
        ])
        self.assertEqual(extract_codex_messages(thread), [])


class TestDomFallback(unittest.TestCase):
    def test_extracts_roles(self):
        html = (
            '<div data-message-author-role="user"><div><p>Hello</p></div></div>'
            '<div data-message-author-role="assistant"><div><p>Hi there</p></div></div>'
        )
        msgs = parse_dom_fallback(html)
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant"])
        self.assertEqual(msgs[0]["text"], "Hello")
        self.assertEqual(msgs[1]["text"], "Hi there")


class TestRender(unittest.TestCase):
    def test_chatgpt_labels(self):
        conv = {
            "title": "T",
            "nodes": [
                {"message": {"id": "1", "author": {"role": "user"}, "content": {"parts": ["Q"]}}, "children": []},
                {"message": {"id": "2", "author": {"role": "assistant"}, "content": {"parts": ["A"]}}, "children": []},
            ],
        }
        msgs = extract_messages(conv)
        out = render_transcript(conv, msgs, "https://chatgpt.com/share/x", "chatgpt")
        self.assertIn("USER", out)
        self.assertIn("ChatGPT", out)
        self.assertIn("Q", out)
        self.assertIn("A", out)
        self.assertIn("T", out)

    def test_claude_labels(self):
        msgs = [
            {"role": "user", "text": "Hello", "model": ""},
            {"role": "assistant", "text": "Hi there", "model": ""},
        ]
        conv = {"snapshot_name": "Claude Chat"}
        out = render_transcript(conv, msgs, "https://claude.ai/share/x", "claude")
        self.assertIn("USER", out)
        self.assertIn("Claude", out)
        self.assertNotIn("ChatGPT", out)
        self.assertIn("Hello", out)
        self.assertIn("Hi there", out)
        self.assertIn("Claude Chat", out)

    def test_codex_labels(self):
        msgs = [
            {"role": "user", "text": "Hello", "model": ""},
            {"role": "assistant", "text": "Hi there", "model": ""},
            {"role": "assistant", "text": "[Files changed: 1]", "model": "", "label": "Codex (files)"},
        ]
        conv = {"title": "Codex Task"}
        out = render_transcript(conv, msgs, "https://chatgpt.com/s/cx_x", "codex")
        self.assertIn("Codex Conversation Transcript", out)
        self.assertIn("USER", out)
        self.assertIn("Codex (files)", out)
        self.assertNotIn("ChatGPT", out)
        self.assertIn("Codex Task", out)

    def test_safe_filename(self):
        self.assertEqual(safe_filename("My Chat: A/B?", "x"), "My-Chat-AB")


if __name__ == "__main__":
    unittest.main()
