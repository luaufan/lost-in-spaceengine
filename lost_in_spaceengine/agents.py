"""Pluggable agent interfaces: OpenAI-compatible Vision API, scripted smoke agent, and random baseline."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import pathlib
import random
import re
from typing import Any

import requests

SYSTEM_PROMPT = """You are playing the "Lost in SpaceEngine" celestial navigation benchmark.

TASK:
You have been teleported to an unknown point several light-years from Earth (the Solar System) in SpaceEngine, facing a random direction, with ALL HUD labels, search boxes, orbits, and constellation overlays disabled.
Your goal is to navigate back to **Earth** (within viewing distance of Earth in the inner Solar System) purely by reading the 1920x1080 starfield:
- Bright nearby stars and constellations (Sirius, Alpha Centauri, Procyon, Orion / Betelgeuse / Rigel, Cassiopeia, Big Dipper, Vega, Altair, Arcturus, Southern Cross, etc.)
- The Milky Way galactic plane, dust lanes, Magellanic Clouds, and Andromeda
- Parallax shifts of nearby stars as you fly sideways (the Sun is a G2V yellow-white star; from 3 to 10 ly away it appears around magnitude +0.5 to +2.5 and sits roughly opposite your displacement from Sol; once you close inside ~0.01 ly / 600 AU, the inner planets become visible as you zoom in and approach Sol -> Earth at ~1 AU).
- The episode ends automatically as a SUCCESS as soon as you fly within viewing distance of Earth (or when you call declare_found, or hit the step limit).

AVAILABLE ACTIONS (reply with ONE valid JSON object only, no markdown fences):
1. {"action": "look", "yaw_deg": <float -180..180>, "pitch_deg": <float -90..90>, "roll_deg": <float -180..180>, "thought": "<short note>"}
   (yaw > 0 turns right, pitch > 0 pitches up, roll > 0 rolls clockwise)
2. {"action": "fly", "direction": "forward|back|left|right|up|down", "duration_s": <float 0.1..6.0>, "thought": "<short note>"}
   (flies at your current speed in ly/s; exact distance = duration_s * current_speed_ly_s)
3. {"action": "set_speed", "ly_per_sec": <float 1e-10..10.0>, "thought": "<short note>"}
   (0.5-2.0 ly/s for interstellar hops; 0.01-0.1 ly/s approaching a candidate star; 1e-5 to 1e-4 ly/s ~ 0.6-6 AU/s inside the Solar System; 1e-8 to 1e-6 ly/s ~ 0.0006-0.06 AU/s for final Earth approach)
4. {"action": "set_fov", "fov_deg": <float 0.5..110.0>, "thought": "<short note>"}
   (45 deg default; 80-100 deg for wide constellation recognition; 2-15 deg to inspect candidate stars and inner planets)
5. {"action": "declare_found", "reasoning": "<why you believe you are at Earth / Solar System>"}
   (manually ends the episode and scores your final distance to Earth and Sol)

Reply with strictly valid JSON."""


class BaseAgent:
    def act(self, image_path: pathlib.Path, step: int, meta: dict, history: list[dict]) -> dict:
        raise NotImplementedError

    async def act_async(self, image_path: pathlib.Path, step: int, meta: dict, history: list[dict]) -> dict:
        return await asyncio.to_thread(self.act, image_path, step, meta, history)


class ScriptedSmokeAgent(BaseAgent):
    """Deterministic 5-step sequence to verify 1080p vision, turning, zoom, speed, flight, and scoring."""

    def act(self, image_path: pathlib.Path, step: int, meta: dict, history: list[dict]) -> dict:
        plan = [
            {"action": "look", "yaw_deg": 45.0, "pitch_deg": 10.0, "thought": "Pan to inspect starfield"},
            {"action": "set_fov", "fov_deg": 75.0, "thought": "Widen FOV to spot constellation patterns"},
            {"action": "set_speed", "ly_per_sec": 1.0, "thought": "Set 1 ly/s cruise speed"},
            {"action": "fly", "direction": "forward", "duration_s": 1.5, "thought": "Test forward flight ~1.5 ly"},
            {"action": "declare_found", "reasoning": "Smoke test complete"},
        ]
        return plan[min(step, len(plan) - 1)]


class RandomBaselineAgent(BaseAgent):
    """Random 3D look-and-fly baseline for calibrating random chance on the spherical shell."""

    def __init__(self, seed: int = 0) -> None:
        self.rng = random.Random(seed)

    def act(self, image_path: pathlib.Path, step: int, meta: dict, history: list[dict]) -> dict:
        if step == meta["max_steps"] - 1:
            return {"action": "declare_found", "reasoning": "Random baseline terminal step"}
        if step % 3 == 0:
            return {
                "action": "look",
                "yaw_deg": round(self.rng.uniform(-120, 120), 1),
                "pitch_deg": round(self.rng.uniform(-60, 60), 1),
                "thought": "random look",
            }
        return {
            "action": "fly",
            "direction": "forward",
            "duration_s": round(self.rng.uniform(0.5, 2.5), 2),
            "thought": "random fly",
        }


class OpenAIVisionAgent(BaseAgent):
    """Vision LLM agent speaking the OpenAI Chat Completions API (OpenAI, Antseed, OpenRouter, Gemini, vLLM, llama.cpp)."""

    def __init__(
        self,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float = 0.2,
        max_tokens: int = 16384,
        reasoning_effort: str | None = "high",
        image_detail: str = "high",
        timeout_s: int = 180,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get(api_key_env, "")
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self.image_detail = image_detail
        self.timeout_s = timeout_s

    def _encode_png(self, path: pathlib.Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    def _extract_json(self, text: str) -> dict[str, Any]:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z0-9]*\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", cleaned, re.S)
            if not m:
                raise
            obj = json.loads(m.group(0))
        # Unwrap occasional nested {"action": {"action": "look", ...}} responses cleanly.
        if isinstance(obj, dict) and isinstance(obj.get("action"), dict):
            obj = obj["action"]
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object, got {type(obj).__name__}")
        return obj

    def act(self, image_path: pathlib.Path, step: int, meta: dict, history: list[dict]) -> dict:
        recent = [
            {
                "step": r.get("step"),
                "action": r.get("action"),
                "status": (r.get("exec_result") or {}).get("status", "error"),
            }
            for r in history[-15:]
            if "action" in r
        ]
        hist_text = json.dumps(recent, indent=2) if recent else "[]"
        user_text = (
            f"Step {step + 1}/{meta['max_steps']} | "
            f"Current speed: {meta['speed_ly_s']:.6g} ly/s | "
            f"Current FOV: {meta['fov_deg']:.1f} deg | "
            f"Spawn shell hint: {meta['min_ly']}-{meta['max_ly']} ly from Earth.\n"
            f"Recent actions:\n{hist_text}\n\n"
            "Inspect the attached 1920x1080 SpaceEngine frame. Think concisely and output your single JSON action."
        )
        b64 = self._encode_png(image_path)
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}", "detail": self.image_detail},
                        },
                    ],
                },
            ],
        }
        if self.reasoning_effort and self.reasoning_effort != "none":
            payload["reasoning_effort"] = self.reasoning_effort

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=self.timeout_s,
        )
        # Gracefully drop reasoning_effort if an OpenAI-compatible backend rejects that field.
        if resp.status_code == 400 and "reasoning_effort" in payload:
            payload.pop("reasoning_effort", None)
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout_s,
            )
        resp.raise_for_status()
        data = resp.json()
        choice = data["choices"][0]
        msg = choice["message"]
        raw_text = msg.get("content")
        if isinstance(raw_text, list):
            raw_text = "".join(part.get("text", "") for part in raw_text if isinstance(part, dict))
        rc = msg.get("reasoning_content") or msg.get("reasoning") or ""
        usage = data.get("usage")
        finish_reason = choice.get("finish_reason")
        if not raw_text:
            err = ValueError(f"Empty content (finish_reason={finish_reason}, usage={usage})")
            err.meta = {  # type: ignore[attr-defined]
                "finish_reason": finish_reason,
                "usage": usage,
                "reasoning_text": rc,
                "raw_response": raw_text,
            }
            raise err
        try:
            parsed = self._extract_json(raw_text)
        except Exception as exc:
            exc.meta = {  # type: ignore[attr-defined]
                "finish_reason": finish_reason,
                "usage": usage,
                "reasoning_text": rc,
                "raw_response": raw_text,
            }
            raise
        parsed["_raw_response"] = raw_text
        parsed["_finish_reason"] = finish_reason
        if usage:
            parsed["_usage"] = usage
        if rc:
            parsed["_reasoning_text"] = rc
            parsed["_reasoning_chars"] = len(rc)
        return parsed
