import json
import unittest
from pathlib import Path
from unittest.mock import patch

from torbridge.local_tools import LocalToolExecutor


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = {
    "tor_connection_status",
    "tor_fetch_page",
    "research_start",
    "research_run_status",
    "research_run_result",
    "research_run_control_text",
    "arti_status",
}


def _load_json(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


class ProviderSchemaTests(unittest.TestCase):
    def test_all_function_schemas_share_the_same_tool_names(self):
        chat = _load_json("integrations/openai-compatible/chat-completions-tools.json")
        responses = _load_json("integrations/openai-compatible/responses-tools.json")
        gemini = _load_json("integrations/gemini/function-declarations.json")

        self.assertEqual({item["function"]["name"] for item in chat}, EXPECTED_TOOLS)
        self.assertEqual({item["name"] for item in responses}, EXPECTED_TOOLS)
        self.assertEqual({item["name"] for item in gemini}, EXPECTED_TOOLS)

    def test_research_start_is_bounded_and_control_actions_are_explicit(self):
        chat = _load_json("integrations/openai-compatible/chat-completions-tools.json")
        functions = {item["function"]["name"]: item["function"] for item in chat}

        urls = functions["research_start"]["parameters"]["properties"]["urls"]
        self.assertEqual(urls["minItems"], 1)
        self.assertEqual(urls["maxItems"], 5)

        action = (
            functions["research_run_control_text"]["parameters"]["properties"]["action"]
        )
        self.assertEqual(action["enum"], ["pause", "resume", "cancel"])


class _FakeProxy:
    async def connection_status(self):
        return '{"reachable":true}'

    async def call_tool(self, name, arguments):
        return json.dumps({"tool": name, "arguments": arguments})


class _FakeResearchService:
    def start_research(self, urls):
        return {"run_id": "run-1", "urls": urls}

    def get_run_status(self, run_id, after_event_id=0, limit=100):
        return {"run_id": run_id, "after_event_id": after_event_id, "limit": limit}

    def get_run_result(self, run_id):
        return {"run_id": run_id, "available": True}

    async def pause_run(self, run_id):
        return {"run_id": run_id, "status": "paused"}

    async def resume_run(self, run_id):
        return {"run_id": run_id, "status": "running"}

    async def cancel_run(self, run_id):
        return {"run_id": run_id, "status": "cancelled"}



class _FakeArtiClient:
    def status(self):
        return {"process": "running", "bootstrap": "ready"}

class LocalToolExecutorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.executor = LocalToolExecutor(
            proxy=_FakeProxy(),
            research_service=_FakeResearchService(),
            arti_client=_FakeArtiClient(),
        )

    async def test_dispatches_research_tools_and_proxy_tools(self):
        status = await self.executor.execute("tor_connection_status", {})
        self.assertIn('"reachable":true', status)

        page = json.loads(
            await self.executor.execute("tor_fetch_page", {"url": "https://docs.python.org/"})
        )
        self.assertEqual(page["tool"], "tor_fetch_page")

        started = json.loads(
            await self.executor.execute(
                "research_start",
                {"urls": ["https://docs.python.org/"]},
            )
        )
        self.assertEqual(started["run_id"], "run-1")

        status = json.loads(
            await self.executor.execute(
                "research_run_status",
                {"run_id": "run-1", "after_event_id": 3, "limit": 25},
            )
        )
        self.assertEqual(status["limit"], 25)

        result = json.loads(
            await self.executor.execute("research_run_result", {"run_id": "run-1"})
        )
        self.assertTrue(result["available"])

        control = json.loads(
            await self.executor.execute(
                "research_run_control_text",
                {"run_id": "run-1", "action": "pause"},
            )
        )
        self.assertEqual(control["status"], "paused")


    async def test_only_read_only_arti_status_is_agent_accessible(self):
        status = json.loads(await self.executor.execute("arti_status", {}))
        self.assertEqual(status["status"]["bootstrap"], "ready")
        for name in ("arti_start", "arti_stop"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                await self.executor.execute(name, {})

    async def test_invalid_optional_arti_configuration_does_not_disable_research_tools(self):
        with patch(
            "torbridge.local_tools.ArtiSidecarClient.from_environment",
            side_effect=ValueError("invalid configured executable"),
        ):
            executor = LocalToolExecutor(
                proxy=_FakeProxy(),
                research_service=_FakeResearchService(),
            )

        status = json.loads(await executor.execute("arti_status", {}))
        self.assertFalse(status["configured"])
        self.assertEqual(
            status["error"],
            "Configured Arti sidecar is unavailable",
        )

        started = json.loads(
            await executor.execute("research_start", {"urls": ["https://docs.python.org/"]})
        )
        self.assertEqual(started["run_id"], "run-1")

    async def test_rejects_unknown_tools_and_unexpected_arguments(self):
        for name in ("unknown_tool", "arti_start", "arti_stop"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                await self.executor.execute(name, {})
        with self.assertRaises(ValueError):
            await self.executor.execute("tor_connection_status", {"url": "https://docs.python.org/"})
        with self.assertRaises(ValueError):
            await self.executor.execute(
                "research_run_control_text",
                {"run_id": "run-1", "action": "open"},
            )
