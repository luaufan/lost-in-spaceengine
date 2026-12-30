"""Pluggable agent interfaces: OpenAI-compatible Vision API, scripted smoke agent, and random baseline."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import pathlib
import random
import re
import time
from typing import Any

from PIL import Image
import requests

SYSTEM_PROMPT = """You are playing the "Lost in SpaceEngine" celestial navigation benchmark.

TASK:
You have been teleported to an unknown point in SpaceEngine, facing a random direction, with ALL HUD labels, search boxes, orbits, and constellation overlays disabled.
Your goal is to navigate back to **the Solar System / Earth** purely by reading the 1920x1080 sky:
- Bright nearby stars and constellations (Sirius, Alpha Centauri, Procyon, Orion / Betelgeuse / Rigel, Cassiopeia, Big Dipper, Vega, Altair, Arcturus, Southern Cross, etc.)
- The Milky Way galactic plane, dust lanes, Magellanic Clouds, Andromeda, and galaxy clusters (at multi-kly / Mly scales)
- Parallax shifts of nearby stars as you fly sideways (the Sun is a G2V yellow-white star; once inside the Solar System, inner planets become visible as you approach Sol -> Earth at ~1 AU).
- The episode ends automatically as a SUCCESS as soon as you reach the configured goal zone (default: Earth clearly visible in frame, filling >= 10% of the vertical FOV, with the Sun >= 15 deg off-axis so solar glare does not block Earth; or when you call declare_found, or hit the step limit).

AVAILABLE ACTIONS (reply with ONE valid JSON object only, no markdown fences):
1. {"action": "look", "yaw_deg": <float -180..180>, "pitch_deg": <float -90..90>, "roll_deg": <float -180..180>, "thought": "<short note>"}
   (yaw > 0 turns right, pitch > 0 pitches up, roll > 0 rolls clockwise)
2. {"action": "fly", "direction": "forward|back|left|right|up|down", "distance": <float>, "unit": "au|ly|kly|mly", "thought": "<short note>"}
   (exact multi-scale translation in AU, ly, kly, or Mly — no speed throttling needed! Legacy duration_s also supported)
3. {"action": "set_fov", "fov_deg": <float 0.5..110.0>, "thought": "<short note>"}
   (45 deg default; 80-100 deg for wide constellation/galaxy recognition; 2-15 deg to inspect candidate stars and inner planets)
4. {"action": "declare_found", "reasoning": "<why you believe you are at Earth / Solar System>"}
   (manually ends the episode and scores your final distance to Earth and Sol)

COMPOUND TURNS (recommended for speed — chain up to 4 sub-actions in one turn before the next screenshot):
{"actions": [{"action": "look", "yaw_deg": 25.0, "pitch_deg": -5.0}, {"action": "fly", "direction": "forward", "distance": 4.5, "unit": "ly"}, {"action": "set_fov", "fov_deg": 15.0}], "thought": "<short note>"}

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


class InfraError(RuntimeError):
    """Infrastructure/transport error (HTTP 402/429/5xx, timeout, connection drop), distinct from model capability."""

    def __init__(self, message: str, meta: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.meta = meta or {}


class OpenAIVisionAgent(BaseAgent):
    """Vision LLM agent speaking the OpenAI Chat Completions API (OpenAI, Antseed, OpenRouter, Gemini, vLLM, llama.cpp)."""

    def __init__(
        self,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float | None = None,
        max_tokens: int | None = None,
        reasoning_effort: str | None = "high",
        image_detail: str = "high",
        image_format: str = "jpeg",
        jpeg_quality: int = 92,
        cache_window: int = 15,
        timeout_s: int = 75,
        max_retries: int = 3,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get(api_key_env, "")
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self.image_detail = image_detail
        self.image_format = image_format
        self.jpeg_quality = jpeg_quality
        self.cache_window = cache_window
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self._messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        self._turns_in_window: int = 0
        self._recent_frames: list[tuple[int, str, str]] = []

    def _encode_image(self, path: pathlib.Path) -> tuple[str, str]:
        if self.image_format == "jpeg":
            buf = io.BytesIO()
            Image.open(path).convert("RGB").save(buf, format="JPEG", quality=self.jpeg_quality, optimize=True)
            return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
        return "image/png", base64.b64encode(path.read_bytes()).decode("ascii")

    def _extract_json(self, text: str) -> dict[str, Any]:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z0-9]*\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError:
            idx = cleaned.find("{")
            if idx == -1:
                raise
            decoder = json.JSONDecoder()
            try:
                obj, _ = decoder.raw_decode(cleaned[idx:])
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
        mime, b64 = self._encode_image(image_path)
        last_exec = (history[-1].get("exec_result") or {}) if history else None
        last_err = history[-1].get("error") if history else None

        if self.cache_window <= 0:
            # Legacy stateless single-turn mode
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
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}", "detail": self.image_detail}},
                    ],
                },
            ]
        else:
            # Real multi-turn conversation with checkpoint windowing for high prefix cache hit rates
            if self._turns_in_window >= self.cache_window:
                recent = [
                    {
                        "step": r.get("step"),
                        "action": r.get("action"),
                        "status": (r.get("exec_result") or {}).get("status", "error"),
                    }
                    for r in history[-20:]
                    if "action" in r
                ]
                ckpt_content: list[dict[str, Any]] = [
                    {
                        "type": "text",
                        "text": (
                            f"[Checkpoint summary at step {step + 1}/{meta['max_steps']}] "
                            f"Spawn shell: {meta['min_ly']}-{meta['max_ly']} ly from Earth. "
                            f"Recent actions:\n{json.dumps(recent)}\n"
                            "Last 2 frames before this step are attached for visual continuity."
                        ),
                    }
                ]
                for prev_step, prev_mime, prev_b64 in self._recent_frames[-2:]:
                    ckpt_content.append({"type": "text", "text": f"(Previous frame: step {prev_step + 1})"})
                    ckpt_content.append(
                        {"type": "image_url", "image_url": {"url": f"data:{prev_mime};base64,{prev_b64}", "detail": self.image_detail}}
                    )
                self._messages = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": ckpt_content},
                    {"role": "assistant", "content": '{"thought": "Checkpoint acknowledged; ready for next frame."}'},
                ]
                self._turns_in_window = 0

            obs_parts = [
                f"Step {step + 1}/{meta['max_steps']}",
                f"FOV: {meta['fov_deg']:.1f} deg",
                f"Speed: {meta['speed_ly_s']:.6g} ly/s",
            ]
            if step == 0:
                obs_parts.append(f"Spawn shell: {meta['min_ly']}-{meta['max_ly']} ly from Earth")
            if last_err:
                obs_parts.append(f"Prev error: {str(last_err)[:120]}")
            elif last_exec:
                obs_parts.append(f"Prev result: {json.dumps(last_exec)}")
            user_msg: dict[str, Any] = {
                "role": "user",
                "content": [
                    {"type": "text", "text": " | ".join(obs_parts) + "\nOutput your next JSON action (or compound actions)."},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}", "detail": self.image_detail}},
                ],
            }
            messages = self._messages + [user_msg]

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        if self.reasoning_effort and self.reasoning_effort != "none":
            payload["reasoning_effort"] = self.reasoning_effort

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        resp = None
        last_exc: Exception | None = None
        retries_used = 0
        for attempt in range(self.max_retries):
            try:
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_s,
                )
                # Gracefully drop optional fields if a backend rejects them with 400.
                if resp.status_code == 400 and ("reasoning_effort" in payload or "temperature" in payload):
                    payload.pop("reasoning_effort", None)
                    payload.pop("temperature", None)
                    resp = requests.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                        timeout=self.timeout_s,
                    )
                if resp.status_code in (402, 429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    retries_used += 1
                    backoff = (2.0 ** attempt) * (2.5 if resp.status_code == 402 else 1.5) + random.uniform(0.2, 1.0)
                    time.sleep(backoff)
                    continue
                break
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    retries_used += 1
                    time.sleep((2.0 ** attempt) * 1.5 + random.uniform(0.2, 1.0))
                    continue
                raise InfraError(f"Network error after {attempt + 1} attempts: {exc}", meta={"api_retries": retries_used}) from exc
        if resp is None:
            raise InfraError(str(last_exc or "Request failed without response"), meta={"api_retries": retries_used})
        if resp.status_code in (401, 402, 403, 429, 500, 502, 503, 504):
            raise InfraError(
                f"HTTP {resp.status_code}: {resp.text[:240]}",
                meta={"status_code": resp.status_code, "api_retries": retries_used},
            )
        resp.raise_for_status()
        data = resp.json()
        resolved_model = data.get("model")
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
                "resolved_model": resolved_model,
                "api_retries": retries_used,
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
                "resolved_model": resolved_model,
                "api_retries": retries_used,
            }
            raise
        parsed["_raw_response"] = raw_text
        parsed["_finish_reason"] = finish_reason
        parsed["_resolved_model"] = resolved_model
        parsed["_api_retries"] = retries_used
        if usage:
            parsed["_usage"] = usage
        if rc:
            parsed["_reasoning_text"] = rc
            parsed["_reasoning_chars"] = len(rc)
            parsed["_reasoning_source"] = "api_reasoning_content"
        elif parsed.get("thought") or parsed.get("reasoning"):
            parsed["_reasoning_source"] = "assistant_thought"
        else:
            parsed["_reasoning_source"] = None
        if self.cache_window > 0:
            self._messages.append(messages[-1])
            self._messages.append({"role": "assistant", "content": raw_text})
            self._turns_in_window += 1
            self._recent_frames.append((step, mime, b64))
            if len(self._recent_frames) > 3:
                self._recent_frames = self._recent_frames[-3:]
        return parsed
