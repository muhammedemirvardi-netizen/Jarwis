"""Strict HID-only (keyboard + mouse) fast action planner & executor — schema v2.1.

Implements the `jarwis_hid_only` contract:
  - schema_version: "2.1"
  - agent_id: "jarwis_hid_only"
  - environment: Windows 10/11, input_backends=["keyboard", "mouse"], cmd_channel="disabled"
  - coord_space: "0_to_1000_normalized"
  - output_contract: "strict_json_only"
  - Destructive UI actions require confirmation (risk_level="high" / requires_confirmation=true)
  - Executes complete multi-step batches in a single thread hop via atomic Win32 SendInput
    with guaranteed release of any held keys on completion or error.
"""

from __future__ import annotations

import base64
import json
import math
import re
import time
from typing import Any

from settings_store import load_settings

SCHEMA_VERSION = "2.1"
AGENT_ID = "jarwis_hid_only"
CMD_CHANNEL = "disabled"
COORD_SPACE = "0_to_1000_normalized"
MAX_STEPS = 24
MAX_DELAY_MS = 300

ALLOWED_DEVICES = frozenset({"keyboard", "mouse"})
ALLOWED_KEYBOARD_OPS = frozenset({"hotkey", "press", "type", "hold", "release"})
ALLOWED_MOUSE_OPS = frozenset({"move", "click", "double_click", "right_click", "drag", "scroll"})
ALLOWED_OPS_BY_DEVICE = {
    "keyboard": ALLOWED_KEYBOARD_OPS,
    "mouse": ALLOWED_MOUSE_OPS,
}
ALLOWED_RISK_LEVELS = frozenset({"low", "medium", "high"})

_FORBIDDEN_PARAM_KEYS = frozenset({
    "cmd", "command", "shell", "script", "powershell", "bash", "sh",
    "file_path", "filepath", "exe", "executable", "argv", "args_shell",
})

_DESTRUCTIVE_RX = re.compile(
    r"(?:\b(?:delete|remove|format|erase|wipe|uninstall|shutdown|restart|reboot|power\s*off|"
    r"sil|kaldır|kaldir|biçimlendir|bicimlendir|kapatmadan|yeniden\s*başlat|yeniden\s*baslat|"
    r"empty\s*recycle|çöp\s*kutusu\s*boşalt|registry|firewall)\b|"
    r"\b(?:bilgisayarı|bilgisayari|pc'?yi|sistemi)\s+kapat\b)",
    re.IGNORECASE,
)

_DESTRUCTIVE_HOTKEYS = frozenset({
    ("shift", "delete"),
    ("shift", "del"),
})

_KEY_ALIAS_MAP = {
    "control": "ctrl",
    "lctrl": "ctrl",
    "rctrl": "ctrl",
    "windows": "win",
    "super": "win",
    "command": "win",
    "meta": "win",
    "return": "enter",
    "escape": "esc",
    "del": "delete",
    "arrowleft": "left",
    "arrowright": "right",
    "arrowup": "up",
    "arrowdown": "down",
    "page_up": "pageup",
    "page_down": "pagedown",
}


def build_hid_contract_spec() -> dict[str, Any]:
    """Return the canonical jarwis_hid_only v2.1 contract schema."""
    return {
        "schema_version": SCHEMA_VERSION,
        "agent_id": AGENT_ID,
        "model_profile": {
            "target_model": "gemini-helium",
            "reasoning_tier": "extra_high",
            "output_contract": "strict_json_only",
        },
        "environment": {
            "os": "windows_10_11",
            "input_backends": ["keyboard", "mouse"],
            "cmd_channel": CMD_CHANNEL,
            "coord_space": COORD_SPACE,
        },
        "rules": [
            "Use ONLY keyboard and mouse actions; never emit shell/CMD commands or file paths.",
            "Prefer hotkeys and focus-aware typing over multi-click GUI navigation.",
            "Batch independent actions into a short ordered list; verify focus before typing.",
            "Mark destructive UI actions (delete, format, close unsaved, shutdown) with risk_level=high and requires_confirmation=true.",
            "Output valid JSON matching response_schema only; no prose outside JSON.",
        ],
        "actions_spec": {
            "keyboard": sorted(ALLOWED_KEYBOARD_OPS),
            "mouse": sorted(ALLOWED_MOUSE_OPS),
        },
        "response_schema": {
            "goal": "string",
            "requires_confirmation": "boolean",
            "steps": [
                {
                    "id": "string",
                    "device": "keyboard|mouse",
                    "op": "string",
                    "params": {},
                    "risk_level": "low|medium|high",
                    "verify": "string",
                }
            ],
        },
    }


def _norm_key_name(key: Any) -> str:
    k = str(key or "").strip().lower()
    return _KEY_ALIAS_MAP.get(k, k)


def _clamp_coord_1000(val: Any) -> float | None:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return max(0.0, min(1000.0, num))


def _coord_1000_to_px(x_1000: float, y_1000: float, bbox: tuple[int, int, int, int]) -> tuple[int, int]:
    vs_l, vs_t, vs_r, vs_b = bbox
    vs_w = max(1, vs_r - vs_l)
    vs_h = max(1, vs_b - vs_t)
    px = vs_l + int(round((max(0.0, min(1000.0, x_1000)) / 1000.0) * max(1, vs_w - 1)))
    py = vs_t + int(round((max(0.0, min(1000.0, y_1000)) / 1000.0) * max(1, vs_h - 1)))
    return px, py


def _clamp_delay_ms(raw: Any, default: int = 0) -> int:
    try:
        v = int(float(raw))
    except (TypeError, ValueError):
        v = default
    return max(0, min(v, MAX_DELAY_MS))


def _is_destructive_step(op: str, params: dict[str, Any], verify: str) -> bool:
    if op == "hotkey":
        norm_keys = tuple(_norm_key_name(k) for k in (params.get("keys") or []))
        if norm_keys in _DESTRUCTIVE_HOTKEYS:
            return True
    if op == "press" and _norm_key_name(params.get("key")) in {"delete", "del"}:
        return True
    if verify and _DESTRUCTIVE_RX.search(verify):
        return True
    return False


def validate_hid_plan(raw_plan: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a jarwis_hid_only v2.1 action plan.

    Strictly rejects shell/CMD channels, unknown devices/ops, and forbidden keys.
    Returns {"valid": bool, "plan": dict, "errors": list[str], "requires_confirmation": bool}.
    """
    errors: list[str] = []
    if not isinstance(raw_plan, dict):
        return {"valid": False, "plan": {}, "errors": ["plan_must_be_object"], "requires_confirmation": False}

    # Block any top-level shell/CMD smuggling
    for bad_k in raw_plan.keys():
        if str(bad_k).strip().lower() in _FORBIDDEN_PARAM_KEYS:
            errors.append(f"forbidden_top_key:{bad_k}")

    goal = str(raw_plan.get("goal") or "").strip()[:300]
    req_confirm = bool(raw_plan.get("requires_confirmation", False))
    if goal and _DESTRUCTIVE_RX.search(goal):
        req_confirm = True

    raw_steps = raw_plan.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        errors.append("steps_must_be_non_empty_list")
        return {"valid": False, "plan": {}, "errors": errors, "requires_confirmation": req_confirm}

    norm_steps: list[dict[str, Any]] = []
    for idx, step in enumerate(raw_steps[:MAX_STEPS]):
        if not isinstance(step, dict):
            errors.append(f"step_{idx}_not_object")
            continue
        sid = str(step.get("id") or f"s{idx + 1}").strip()[:40]
        device = str(step.get("device") or "").strip().lower()
        op = str(step.get("op") or "").strip().lower()
        risk = str(step.get("risk_level") or "low").strip().lower()
        verify = str(step.get("verify") or "").strip()[:200]
        params = step.get("params") if isinstance(step.get("params"), dict) else {}

        if device not in ALLOWED_DEVICES:
            errors.append(f"{sid}:invalid_device:{device}")
            continue
        if op not in ALLOWED_OPS_BY_DEVICE[device]:
            errors.append(f"{sid}:invalid_op:{device}.{op}")
            continue
        if risk not in ALLOWED_RISK_LEVELS:
            risk = "medium"

        # Reject any shell/CMD/file-path keys
        bad_param = [k for k in params.keys() if str(k).strip().lower() in _FORBIDDEN_PARAM_KEYS]
        if bad_param:
            errors.append(f"{sid}:forbidden_params:{','.join(map(str, bad_param))}")
            continue

        norm_params: dict[str, Any] = {}
        if device == "keyboard":
            if op == "hotkey":
                keys_raw = params.get("keys")
                if not isinstance(keys_raw, list) or not keys_raw:
                    errors.append(f"{sid}:hotkey_keys_required")
                    continue
                norm_params["keys"] = [_norm_key_name(k) for k in keys_raw if str(k).strip()]
                if not norm_params["keys"]:
                    errors.append(f"{sid}:hotkey_keys_empty")
                    continue
                norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
            elif op in {"press", "hold", "release"}:
                key_raw = params.get("key") or (params.get("keys")[0] if isinstance(params.get("keys"), list) and params.get("keys") else "")
                key_str = str(key_raw or "").strip()
                # Normalize combos emitted as press("ctrl+t") or press("shift+delete") into proper hotkey ops!
                if op == "press" and "+" in key_str:
                    parts = [_norm_key_name(part) for part in key_str.split("+") if part.strip()]
                    if len(parts) >= 2:
                        op = "hotkey"
                        norm_params["keys"] = parts[:4]
                        norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
                    elif len(parts) == 1:
                        norm_params["key"] = parts[0]
                        norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
                    else:
                        errors.append(f"{sid}:key_required")
                        continue
                else:
                    key_val = _norm_key_name(key_str)
                    if not key_val:
                        errors.append(f"{sid}:key_required")
                        continue
                    norm_params["key"] = key_val
                    norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
            elif op == "type":
                text_val = str(params.get("text") if params.get("text") is not None else "")
                if not text_val and not params.get("enter"):
                    errors.append(f"{sid}:type_text_empty")
                    continue
                norm_params["text"] = text_val[:2000]
                norm_params["enter"] = bool(params.get("enter", False))
                norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
        else:
            # mouse ops (0..1000 normalized)
            if op in {"move", "click", "double_click", "right_click"}:
                x_v = _clamp_coord_1000(params.get("x"))
                y_v = _clamp_coord_1000(params.get("y"))
                if x_v is None or y_v is None:
                    errors.append(f"{sid}:mouse_xy_required_0_1000")
                    continue
                norm_params["x"] = x_v
                norm_params["y"] = y_v
                norm_params["button"] = "right" if op == "right_click" else str(params.get("button") or "left").strip().lower()
                if norm_params["button"] not in {"left", "right"}:
                    norm_params["button"] = "left"
                mods_raw = params.get("modifiers")
                if isinstance(mods_raw, list):
                    norm_params["modifiers"] = [_norm_key_name(m) for m in mods_raw if _norm_key_name(m) in {"ctrl", "shift", "alt", "win"}]
                if params.get("target_text"):
                    norm_params["target_text"] = str(params.get("target_text"))[:160]
                if params.get("target_relation"):
                    norm_params["target_relation"] = str(params.get("target_relation")).strip().lower()
                norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
            elif op == "drag":
                x1 = _clamp_coord_1000(params.get("x1", params.get("from_x", params.get("x"))))
                y1 = _clamp_coord_1000(params.get("y1", params.get("from_y", params.get("y"))))
                x2 = _clamp_coord_1000(params.get("x2", params.get("to_x")))
                y2 = _clamp_coord_1000(params.get("y2", params.get("to_y")))
                if None in (x1, y1, x2, y2):
                    errors.append(f"{sid}:drag_coords_required_0_1000")
                    continue
                norm_params["x1"], norm_params["y1"], norm_params["x2"], norm_params["y2"] = x1, y1, x2, y2
                norm_params["button"] = "right" if str(params.get("button") or "left").lower() == "right" else "left"
                norm_params["duration_ms"] = max(0, min(int(params.get("duration_ms") or 55), 1000))
                norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)
            elif op == "scroll":
                try:
                    amt = int(params.get("amount", params.get("delta", -3)))
                except (TypeError, ValueError):
                    amt = -3
                norm_params["amount"] = max(-20, min(amt, 20))
                if params.get("x") is not None and params.get("y") is not None:
                    sx = _clamp_coord_1000(params.get("x"))
                    sy = _clamp_coord_1000(params.get("y"))
                    if sx is not None and sy is not None:
                        norm_params["x"], norm_params["y"] = sx, sy
                norm_params["delay_ms"] = _clamp_delay_ms(params.get("delay_ms"), default=0)

        if _is_destructive_step(op, norm_params, verify):
            risk = "high"
        if risk == "high":
            req_confirm = True

        norm_steps.append({
            "id": sid,
            "device": device,
            "op": op,
            "params": norm_params,
            "risk_level": risk,
            "verify": verify,
        })

    if not norm_steps and not errors:
        errors.append("no_valid_steps")

    plan = {
        "schema_version": SCHEMA_VERSION,
        "agent_id": AGENT_ID,
        "goal": goal,
        "requires_confirmation": req_confirm,
        "steps": norm_steps,
    }
    return {
        "valid": len(errors) == 0 and len(norm_steps) > 0,
        "plan": plan,
        "errors": errors,
        "requires_confirmation": req_confirm,
    }


def execute_hid_plan(
    raw_plan: dict[str, Any],
    *,
    confirmed: bool = False,
    dry_run: bool = False,
    honor_delays: bool = True,
    max_total_delay_ms: int = 800,
    ground_local: bool = False,
) -> dict[str, Any]:
    """Validate and execute a jarwis_hid_only v2.1 batch in one tight loop via Win32 SendInput."""
    t0 = time.perf_counter()
    check = validate_hid_plan(raw_plan)
    if not check["valid"]:
        return {
            "success": False,
            "schema_version": SCHEMA_VERSION,
            "agent_id": AGENT_ID,
            "cmd_channel": CMD_CHANNEL,
            "error": "invalid_hid_plan",
            "errors": check["errors"],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    plan = check["plan"]
    if check["requires_confirmation"] and not confirmed:
        return {
            "success": False,
            "blocked": True,
            "requires_confirmation": True,
            "schema_version": SCHEMA_VERSION,
            "agent_id": AGENT_ID,
            "plan": plan,
            "error": "confirmation_required",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "schema_version": SCHEMA_VERSION,
            "agent_id": AGENT_ID,
            "cmd_channel": CMD_CHANNEL,
            "coord_space": COORD_SPACE,
            "plan": plan,
            "steps_executed": 0,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    import screen_pilot as sp

    if not sp.IS_WINDOWS:
        return {"success": False, "error": "windows_only"}

    bbox = sp.virtual_screen_bbox()
    held_keys: list[str] = []
    results: list[dict[str, Any]] = []
    delay_budget = float(max(0, max_total_delay_ms))

    # Optional local grounding cache for steps that include target_text
    idx = None
    fg_now: dict[str, Any] = {}
    if ground_local:
        try:
            from screen_indexer import get_foreground_window_info, get_screen_indexer

            idx = get_screen_indexer()
            fg_now = get_foreground_window_info()
        except Exception:
            idx = None

    try:
        for step in plan["steps"]:
            st_t0 = time.perf_counter()
            sid = step["id"]
            device = step["device"]
            op = step["op"]
            p = step["params"]
            extra: dict[str, Any] = {}

            if device == "keyboard":
                if op == "hotkey":
                    sp.press_hotkey(p["keys"])
                    extra["keys"] = p["keys"]
                elif op == "press":
                    sp.press_key(p["key"])
                    extra["key"] = p["key"]
                elif op == "hold":
                    sp.hold_key(p["key"])
                    if p["key"] not in held_keys:
                        held_keys.append(p["key"])
                    extra["key"] = p["key"]
                elif op == "release":
                    sp.release_key(p["key"])
                    if p["key"] in held_keys:
                        held_keys.remove(p["key"])
                    extra["key"] = p["key"]
                elif op == "type":
                    # Per-char delay only when explicitly requested and small; otherwise 1 atomic SendInput!
                    char_delay = int(p.get("delay_ms") or 0) if honor_delays else 0
                    # When typing a whole word/URL, keep it snappy: cap per-char delay at 0ms unless short (<24) and small
                    eff_char_delay = char_delay if (0 < char_delay <= 15 and len(p["text"]) <= 12 and delay_budget > 0) else 0
                    sp.type_text_fast(p["text"], enter=bool(p.get("enter", False)), delay_ms=eff_char_delay)
                    extra["chars"] = len(p["text"])
                    extra["enter"] = bool(p.get("enter", False))
            else:
                if op in {"move", "click", "double_click", "right_click"}:
                    px, py = _coord_1000_to_px(p["x"], p["y"], bbox)
                    method = "hid_norm"
                    target_text = p.get("target_text")
                    if target_text and idx is not None:
                        approx_x = p["x"] / 1000.0
                        approx_y = p["y"] / 1000.0
                        hit = None
                        if fg_now.get("hwnd"):
                            hit = idx.coord_cache.lookup(fg_now, target_text, p.get("target_relation") or "center", bbox=bbox)
                        if hit is None:
                            hit = idx.resolve_target(target_text, approx_x=approx_x, approx_y=approx_y)
                        if hit is None:
                            hit = idx.scan_ocr_region_live(target_text, approx_x=approx_x, approx_y=approx_y)
                        if hit is not None and hit.get("point") is not None:
                            vs_l, vs_t, vs_r, vs_b = bbox
                            px = vs_l + int(round(hit["point"][0] * max(1, vs_r - vs_l - 1)))
                            py = vs_t + int(round(hit["point"][1] * max(1, vs_b - vs_t - 1)))
                            method = str(hit.get("method") or "hid_grounded")
                    if op == "move":
                        sp.move_mouse(px, py, smooth=False)
                    else:
                        mods = list(held_keys) + [m for m in (p.get("modifiers") or []) if m not in held_keys]
                        # Hold only extra modifiers for this click (already-held keys stay held until release!)
                        extra_mods = [m for m in (p.get("modifiers") or []) if m not in held_keys]
                        sp.atomic_click(
                            px,
                            py,
                            button="right" if op == "right_click" else p.get("button", "left"),
                            double=(op == "double_click"),
                            modifiers=extra_mods,
                        )
                        extra["modifiers"] = mods
                    extra["x"] = px
                    extra["y"] = py
                    extra["method"] = method
                elif op == "drag":
                    x1, y1 = _coord_1000_to_px(p["x1"], p["y1"], bbox)
                    x2, y2 = _coord_1000_to_px(p["x2"], p["y2"], bbox)
                    sp.drag_mouse(x1, y1, x2, y2, button=p.get("button", "left"), duration_ms=int(p.get("duration_ms") or 55))
                    extra.update({"x1": x1, "y1": y1, "x2": x2, "y2": y2})
                elif op == "scroll":
                    if "x" in p and "y" in p:
                        sx, sy = _coord_1000_to_px(p["x"], p["y"], bbox)
                        sp.move_mouse(sx, sy, smooth=False)
                    sp.scroll_mouse(int(p["amount"]))
                    extra["amount"] = int(p["amount"])

            # Optional tiny post-step settle delay (clamped tightly to keep batch ultra-fast)
            if honor_delays and op != "type":
                d_ms = min(float(p.get("delay_ms") or 0), 60.0, delay_budget)
                if d_ms > 0:
                    time.sleep(d_ms / 1000.0)
                    delay_budget -= d_ms

            results.append({
                "id": sid,
                "device": device,
                "op": op,
                "success": True,
                "ms": round((time.perf_counter() - st_t0) * 1000.0, 2),
                **extra,
            })
    except Exception as exc:
        return {
            "success": False,
            "schema_version": SCHEMA_VERSION,
            "agent_id": AGENT_ID,
            "cmd_channel": CMD_CHANNEL,
            "coord_space": COORD_SPACE,
            "error": str(exc)[:240],
            "steps_executed": len(results),
            "results": results,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    finally:
        # Safety: never leave Ctrl/Shift/Alt/Win stuck down after a batch!
        for k in reversed(held_keys):
            try:
                sp.release_key(k)
            except Exception:
                pass

    return {
        "success": True,
        "schema_version": SCHEMA_VERSION,
        "agent_id": AGENT_ID,
        "cmd_channel": CMD_CHANNEL,
        "coord_space": COORD_SPACE,
        "goal": plan["goal"],
        "steps_executed": len(results),
        "results": results,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _extract_strict_json(raw_text: str) -> dict[str, Any] | None:
    cleaned = str(raw_text or "").strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            try:
                obj = json.loads(cleaned[start:end + 1])
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def plan_hid_v21(
    intent: str,
    *,
    screenshot_bytes: bytes | None = None,
    max_dim: int = 768,
    quality: int = 52,
) -> dict[str, Any]:
    """Generate a strict jarwis_hid_only v2.1 JSON plan over keep-alive REST Vision."""
    clean_intent = str(intent or "").strip()[:1000]
    if not clean_intent:
        return {"success": False, "error": "empty_intent"}

    t0 = time.perf_counter()
    try:
        settings = load_settings(include_secrets=True)
        api_key = str((settings.get("ai") or {}).get("api_key") or "").strip()
        if not api_key:
            return {"success": False, "error": "api_key_missing"}

        import screen_pilot as sp

        if screenshot_bytes is None:
            cap = sp.ScreenPilot().capture_bytes(delay_sec=0.0, max_dim=max_dim, quality=quality)
            screenshot_bytes = cap.get("raw_bytes") or b""
        if not screenshot_bytes:
            return {"success": False, "error": "empty_capture"}

        contract = build_hid_contract_spec()
        sys_prompt = (
            "You are jarwis_hid_only (schema_version 2.1). "
            "Output ONLY valid JSON matching response_schema — zero prose outside JSON. "
            "RULES: Use ONLY keyboard (hotkey,press,type,hold,release) and mouse (move,click,double_click,right_click,drag,scroll). "
            "For key combinations ALWAYS use op='hotkey' with params.keys array (e.g. {\"keys\":[\"Ctrl\",\"t\"]}), never press('ctrl+t'). "
            "For typing + submit use params.enter=true inside op='type'. "
            "cmd_channel is DISABLED — never emit shell/CMD commands or file paths. "
            "Prefer hotkeys and focus-aware typing over GUI clicks. "
            "Coordinates are 0_to_1000_normalized (x,y in 0..1000). "
            "Mark destructive actions (delete, format, close unsaved, shutdown) with risk_level='high' and requires_confirmation=true.\n"
            f"CONTRACT: {json.dumps(contract['response_schema'], ensure_ascii=False)}"
        )
        b64_img = base64.b64encode(screenshot_bytes).decode("ascii")
        sess = sp._get_vision_session()
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        models: list[tuple[str, dict[str, Any], float]] = [
            ("gemini-3.1-flash-lite", {"thinkingConfig": {"thinkingBudget": 0}, "mediaResolution": "MEDIA_RESOLUTION_LOW"}, 3.2),
            ("gemini-2.5-flash", {"thinkingConfig": {"thinkingBudget": 0}, "mediaResolution": "MEDIA_RESOLUTION_LOW"}, 3.8),
            ("gemini-3.5-flash-lite", {"mediaResolution": "MEDIA_RESOLUTION_LOW"}, 4.8),
        ]
        last_err = ""
        now_m = time.monotonic()
        ordered = [m for m in models if now_m >= sp._VISION_MODEL_COOLDOWN.get(m[0], 0.0)] or models
        for model_name, extra_cfg, timeout_s in ordered:
            payload = {
                "systemInstruction": {"parts": [{"text": sys_prompt}]},
                "contents": [{
                    "parts": [
                        {"inlineData": {"mimeType": "image/jpeg", "data": b64_img}},
                        {"text": f"INTENT: {clean_intent}"},
                    ]
                }],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                    "maxOutputTokens": 512,
                    **extra_cfg,
                },
            }
            url = f"{sp._VISION_API_BASE}/models/{model_name}:generateContent"
            try:
                if sess is not None:
                    resp = sess.post(url, headers=headers, json=payload, timeout=(1.5, timeout_s))
                    if resp.status_code in (429, 503, 504):
                        sp._VISION_MODEL_COOLDOWN[model_name] = time.monotonic() + sp._parse_retry_delay_sec(resp.text, 30.0)
                        last_err = f"{model_name}:HTTP_{resp.status_code}"
                        continue
                    if resp.status_code != 200:
                        last_err = f"{model_name}:HTTP_{resp.status_code}"
                        continue
                    data = resp.json()
                    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])
                    raw_txt = "".join(str(p.get("text") or "") for p in parts)
                else:
                    last_err = "requests_unavailable"
                    break
                parsed = _extract_strict_json(raw_txt)
                if parsed is None:
                    last_err = f"{model_name}:invalid_json"
                    continue
                checked = validate_hid_plan(parsed)
                if not checked["valid"]:
                    last_err = f"{model_name}:schema:{','.join(checked['errors'][:3])}"
                    continue
                return {
                    "success": True,
                    "schema_version": SCHEMA_VERSION,
                    "agent_id": AGENT_ID,
                    "model": model_name,
                    "plan": checked["plan"],
                    "requires_confirmation": checked["requires_confirmation"],
                    "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }
            except Exception as exc:
                last_err = f"{model_name}:{str(exc)[:140]}"
                continue
        return {
            "success": False,
            "schema_version": SCHEMA_VERSION,
            "agent_id": AGENT_ID,
            "error": last_err or "hid_plan_failed",
            "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)[:200], "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2)}
