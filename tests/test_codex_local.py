"""Offline protocol fixtures. No project startup, account lookup or CLI launch."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from services import codex_local as codex


def reply(n, result):
    return {"id": n, "result": result}


def fixtures():
    return [
        reply(1, {}),
        reply(2, {"account": {"type": "chatgpt"}}),
        reply(3, {
            "thread": {"id": "t", "ephemeral": True, "environments": []},
            "approvalPolicy": "never", "isolatedDynamicTools": True,
            "sandbox": {"type": "readOnly", "networkAccess": False},
            "modelProvider": "openai",
        }),
        reply(4, {"turn": {"id": "u"}}),
        {"method": "item/completed", "params": {
            "threadId": "t", "turnId": "u",
            "item": {"type": "agentMessage", "text": "Synthetic answer"},
        }},
        {"method": "turn/completed", "params": {
            "threadId": "t", "turn": {"id": "u", "status": "completed"},
        }},
    ]


class CodexTests(unittest.IsolatedAsyncioTestCase):
    async def simulate(self, events):
        self.sent = []
        writer = Mock(drain=AsyncMock())
        writer.write.side_effect = lambda data: self.sent.append(json.loads(data))
        reader = asyncio.StreamReader()
        for event in events:
            reader.feed_data(json.dumps(event).encode() + b"\n")
        reader.feed_eof()
        return await codex._exchange(reader, writer, "/synthetic", "Study", "fixture question")

    async def test_text_only(self):
        self.assertEqual(await self.simulate(fixtures()), "Synthetic answer")
        self.assertEqual([m["method"] for m in self.sent], [
            "initialize", "initialized", "account/read", "thread/start", "turn/start",
        ])
        params = self.sent[3]["params"]
        self.assertEqual(params["sandbox"], "read-only")
        self.assertEqual(params["approvalPolicy"], "never")
        self.assertTrue(params["isolatedDynamicTools"] and params["ephemeral"])
        self.assertEqual(params["dynamicTools"], [])
        self.assertEqual(params["environments"], [])
        self.assertNotIn("fixture question", str(self.sent[:-1]))
        self.assertIn("fixture question", str(self.sent[-1]))

    async def test_no_fallback_to_api_login(self):
        for account in (None, {"type": "apiKey"}):
            events = fixtures()
            events[1]["result"]["account"] = account
            with self.assertRaisesRegex(codex.CodexError, "ChatGPT"):
                await self.simulate(events)
            self.assertEqual(self.sent[-1]["method"], "account/read")

    async def test_policy_mismatch_blocks_prompt(self):
        for override in (
            {"approvalPolicy": "on-request"}, {"modelProvider": "other"},
            {"sandbox": {"type": "workspaceWrite"}},
            {"sandbox": {"type": "readOnly", "networkAccess": True}},
            {"thread": {"ephemeral": True, "environments": ["local"]}},
            {"thread": {"ephemeral": False, "environments": []}},
            {"isolatedDynamicTools": False}, None,
        ):
            events = fixtures()
            start = events[2]["result"]
            if override is None:
                del start["isolatedDynamicTools"]
            else:
                start.update(override)
            with self.assertRaisesRegex(codex.CodexError, "isolation"):
                await self.simulate(events)
            self.assertNotIn("fixture question", str(self.sent))

    async def test_no_server_requests(self):
        events = fixtures()
        events.insert(4, {"id": 9, "method": "item/commandExecution/requestApproval"})
        with self.assertRaisesRegex(codex.CodexError, "unsupported action"):
            await self.simulate(events)
        self.assertEqual(len(self.sent), 5)

    async def test_rpc_error_does_not_echo_raw_details(self):
        events = fixtures()
        events[2] = {"id": 3, "error": {"code": -32602, "message": "synthetic private detail"}}
        with self.assertRaises(codex.CodexError) as caught:
            await self.simulate(events)
        self.assertNotIn("private detail", str(caught.exception))
        self.assertNotIn("fixture question", str(self.sent))

    async def test_missing_cli(self):
        with patch.object(codex.os, "get_exec_path", return_value=[]):
            with self.assertRaisesRegex(codex.CodexError, "CLI not found"):
                await codex.generate("fixture", "example")

    async def test_no_partial_or_unrelated_answers(self):
        events = fixtures()
        events[4]["params"]["turnId"] = "other"
        with self.assertRaises(codex.CodexError):
            await self.simulate(events)
        events = fixtures()
        events[-1]["params"]["turn"]["status"] = "failed"
        with self.assertRaises(codex.CodexError):
            await self.simulate(events)

    async def test_child_process_boundary(self):
        process = Mock(returncode=None, communicate=AsyncMock())
        with patch.object(codex, "_executable", return_value="synthetic-cli"), \
             patch.object(asyncio, "create_subprocess_exec", return_value=process) as spawn, \
             patch.object(codex, "_exchange", side_effect=TimeoutError):
            with self.assertRaisesRegex(codex.CodexError, "timed out"):
                await codex.generate("fixture", "synthetic input")
        self.assertEqual(spawn.call_args.args, (
            "synthetic-cli", "app-server", "--forced-login-method", "chatgpt",
            "--listen", "stdio://",
        ))
        self.assertNotIn("OPENAI_API_KEY", spawn.call_args.kwargs["env"])
        process.kill.assert_called_once()
        process.communicate.assert_awaited_once()

    async def test_shared_provider(self):
        from models.schemas import AppSettingsUpdate
        from services.llm import GeminiService
        service = GeminiService(provider=AppSettingsUpdate(ai_provider="codex").ai_provider)
        chunks = [{"text": "Synthetic fact", "metadata": {"filename": "test", "page_num": 1}}]
        with patch.object(codex, "generate", return_value="Synthetic answer") as generate:
            self.assertEqual(await service.test_connection(), "Synthetic answer")
            await service.answer_general("Example")
            await service.answer("Example", chunks)
            await service.generate_from_context("Study guide", chunks)
            streamed = [part async for part in service.stream_answer("Example", chunks)]
            self.assertEqual(streamed, ["Synthetic answer"])
            self.assertEqual(generate.await_count, 5)
