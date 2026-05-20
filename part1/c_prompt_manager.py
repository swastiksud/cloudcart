"""Part 1C: PromptManager that loads versioned YAML prompts, compiles to a ChatPromptTemplate,
validates inputs and invokes an LLM callable.

This implementation is robust in environments without a real LangChain LLM by formatting
the compiled prompt to a single string and calling an `llm_callable(prompt_str)` that
returns either plain text or a provider JSON object (the helpers in the repo know how
to extract the text when needed).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

try:
    # langchain_core may not be installed in all environments — we treat it as optional
    from langchain_core.prompts import ChatPromptTemplate
except Exception:  # pragma: no cover - graceful fallback
    ChatPromptTemplate = None

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROMPTS_DIR = PROJECT_ROOT / "prompts" / "cloudcart"

load_dotenv(PROJECT_ROOT / ".env")


class PromptManager:
    """Loads versioned YAML (4-layer spec), compiles ChatPromptTemplate, invokes LLM after validation."""

    def __init__(self, llm_callable: Any | None = None):
        self._llm_callable = llm_callable
        self._path: Path | None = None
        self._data: dict[str, Any] = {}
        self._template: Any | None = None

    def load(self, path: str | Path) -> dict[str, Any]:
        """Parse YAML from disk (follows symlinks). Invalidates compiled template."""
        self._path = Path(path).resolve()
        if not self._path.exists():
            raise FileNotFoundError(f"Prompt file not found: {self._path}")
        with open(self._path, encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        if raw is None:
            raise ValueError(f"Empty YAML: {self._path}")
        self._data = raw
        self._template = None
        return self._data

    def compile(self) -> Any:
        """Build ChatPromptTemplate: system layers + few-shot message pairs + human slot."""
        if not self._data:
            raise RuntimeError("Call load(path) before compile().")

        sp = self._data.get("system_prompt") or {}

        # Support legacy single-field `text` OR 4-layer role/constraints/output_format.
        if isinstance(sp, str) and sp.strip():
            base_system = sp.strip()
        else:
            if isinstance(sp, dict) and sp.get("text"):
                base_system = str(sp["text"]).strip()
            else:
                system_chunks = []
                if role := (sp.get("role") if isinstance(sp, dict) else None):
                    system_chunks.append(role.strip())
                if constraints := (sp.get("constraints") if isinstance(sp, dict) else None):
                    system_chunks.append(constraints.strip())
                if prohibited := (sp.get("prohibited_behaviors") if isinstance(sp, dict) else None):
                    system_chunks.append(f"Prohibited behaviors:\n{prohibited.strip()}")
                if output_fmt := (sp.get("output_format") if isinstance(sp, dict) else None):
                    system_chunks.append(f"Output shape:\n{output_fmt.strip()}")
                base_system = "\n\n".join(system_chunks)
                if not base_system.strip():
                    raise ValueError("system_prompt must define `text` or role/constraints fields.")

        messages: list[tuple[str, str]] = [("system", base_system)]

        for ex in self._data.get("few_shot_examples") or []:
            inp = (ex.get("input") or "").strip()
            out = (ex.get("output") or "").strip()
            if inp and out:
                messages.append(("human", inp))
                messages.append(("ai", out))

        # final human slot — choose slot shape based on input_schema format
        schema_root = self._data.get("input_schema") or {}
        if isinstance(schema_root, list):
            # legacy prompts expect a single `user_input` variable
            messages.append(("human", "{user_input}"))
        else:
            messages.append(("human", "Customer name: {customer_name}\n\nIssue:\n{user_issue}"))

        if ChatPromptTemplate:
            try:
                # LangChain may attempt to parse braces inside messages which can raise
                # format-related errors if the message text contains JSON-like braces.
                # Attempt to build the ChatPromptTemplate, but fall back to a safe
                # manual template when parsing fails.
                self._template = ChatPromptTemplate.from_messages(messages)
            except Exception:
                self._template = messages
        else:
            # Fallback: store the messages for simple string formatting
            self._template = messages

        return self._template

    def _validate_variables(self, variables: dict[str, Any]) -> None:
        schema_root = self._data.get("input_schema") or {}
        # Support legacy format where input_schema is a list of field dicts
        if isinstance(schema_root, list):
            defs = {}
            for field in schema_root:
                name = field.get("name")
                if name:
                    # copy rules except the name key
                    copy = dict(field)
                    copy.pop("name", None)
                    defs[name] = copy
        else:
            defs = schema_root.get("variables") or {}
        if not defs:
            raise ValueError("input_schema.variables missing in YAML.")

        unknown = set(variables) - set(defs)
        if unknown:
            raise ValueError(f"Unknown variables: {sorted(unknown)}")

        for name, rules in defs.items():
            req = rules.get("required", False)
            if req and (name not in variables or variables[name] is None):
                raise ValueError(f"Missing required variable: {name}")

            if name not in variables:
                continue

            val = variables[name]
            typ = rules.get("type", "string")
            if typ == "string" and not isinstance(val, str):
                raise TypeError(f"{name} must be str, got {type(val).__name__}")

            max_len = rules.get("max_length")
            if max_len is not None and isinstance(val, str) and len(val) > max_len:
                raise ValueError(f"{name} exceeds max_length={max_len}")

            pattern = rules.get("pattern")
            if pattern and isinstance(val, str):
                if not re.search(pattern, val):
                    raise ValueError(f"{name} failed pattern validation.")

    def invoke(self, variables: dict[str, Any], llm_callable: Any | None = None) -> dict[str, Any]:
        """Validate variables against YAML schema → build prompt → call llm_callable and return result."""
        # Support legacy `input_schema` format where variables are defined as a list
        # with a single `user_input` field. If the caller supplied `customer_name`
        # and `user_issue` instead, synthesize `user_input` so validation succeeds.
        schema_root = self._data.get("input_schema") or {}
        if isinstance(schema_root, list):
            if "user_input" not in variables:
                cn = variables.get("customer_name")
                ui = variables.get("user_issue")
                if cn or ui:
                    variables = dict(variables)
                    if cn and ui:
                        variables["user_input"] = f"Customer name: {cn}\n\n{ui}"
                    else:
                        variables["user_input"] = ui or cn or ""
                    # Remove the legacy split fields so validation only sees expected keys
                    variables.pop("customer_name", None)
                    variables.pop("user_issue", None)

        self._validate_variables(variables)
        if self._template is None:
            self.compile()

        # Use provided callable, instance-level callable, or try to load provider client
        llm = llm_callable or self._llm_callable

        # Format prompt: if we have a ChatPromptTemplate use its formatting helpers, otherwise join messages.
        if ChatPromptTemplate and hasattr(self._template, "format_prompt"):
            try:
                # `format_prompt` returns a PromptValue — coerce to text where possible
                prompt_value = self._template.format_prompt(**variables)
                prompt_text = str(prompt_value)
            except Exception:
                # last-resort: build manual string
                prompt_text = self._build_manual_prompt(variables)
        else:
            prompt_text = self._build_manual_prompt(variables)

        if llm is None:
            # Best-effort: try to use the lightweight Gemini client if available
            try:
                from config.geminin_llm import load_config, create_client

                cfg = load_config()
                client = create_client(cfg)
                raw = client(prompt_text)
                return {
                    "status": "ok",
                    "prompt_version": (self._data.get("metadata") or {}).get("version"),
                    "prompt_file": str(self._path),
                    "response": raw,
                }
            except Exception:
                raise RuntimeError("No llm_callable provided and no usable client available.")

        # Call the provided callable — it may return either text or provider JSON
        res = llm(prompt_text)

        return {
            "status": "ok",
            "prompt_version": (self._data.get("metadata") or {}).get("version"),
            "prompt_file": str(self._path),
            "response": res,
        }

    def _build_manual_prompt(self, variables: dict[str, Any]) -> str:
        parts = []
        for role, txt in (self._template or []):
            parts.append(f"[{role.upper()}]\n{txt}\n")

        # simple variable substitution
        joined = "\n".join(parts)
        # Avoid calling str.format on the whole prompt because system/few-shot
        # segments may contain JSON-like braces (e.g. {"order_id": "string"})
        # which `format` interprets as replacement fields and raises
        # "Nested replacement fields are not allowed". Instead, only replace
        # the known user variables explicitly.
        try:
            safe = joined
            # Replace the legacy single `user_input` if present
            if "{user_input}" in safe:
                user_input_val = variables.get("user_input")
                if user_input_val is None:
                    # try to build from customer_name + user_issue
                    cn = variables.get("customer_name", "")
                    ui = variables.get("user_issue", "")
                    if cn and ui:
                        user_input_val = f"Customer name: {cn}\n\n{ui}"
                    else:
                        user_input_val = ui or cn or ""
                safe = safe.replace("{user_input}", str(user_input_val))

            # Replace customer_name and user_issue where present
            safe = safe.replace("{customer_name}", str(variables.get("customer_name", "")))
            safe = safe.replace("{user_issue}", str(variables.get("user_issue", "")))
            return safe
        except Exception:
            return joined


def set_current_symlink(target_version_file: str) -> Path:
    """
    Point prompts/current.yaml at target_version_file (e.g. 'v1.1.0.yaml').
    Uses a relative symlink when supported; falls back to copying bytes for portability.
    """
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    link = PROMPTS_DIR / "current.yaml"
    target = PROMPTS_DIR / target_version_file
    if not target.is_file():
        raise FileNotFoundError(f"Version file missing: {target}")

    if link.exists() or link.is_symlink():
        link.unlink()

    try:
        link.symlink_to(target_version_file)
    except OSError:
        link.write_bytes(target.read_bytes())

    return link.resolve()


def demo_part_c() -> None:
    """C.3 usage + C.4 version swap via symlink.

    Demonstrates loading `prompts/current.yaml`, compiling, invoking with a simulator
    and then flipping the symlink to a new version file to show the new behavior.
    """
    current_file = PROMPTS_DIR / "current.yaml"

    print("— C.3 — Load compile/current symlink —")
    mgr = PromptManager()
    mgr.load(current_file)
    mgr.compile()
    print(f"  Resolved file: {mgr._path}")
    print(f"  Metadata version: {mgr._data['metadata']['version']}")

    sample = {
        "customer_name": "John Doe",
        "user_issue": "My promo code WELCOME123 failed at checkout—can you explain typical causes?",
    }
    out = mgr.invoke(sample, llm_callable=simulate_llm)
    print(f"  invoke() prompt_version={out['prompt_version']}")
    print(f"  response excerpt: {(str(out['response']) or '')[:280].strip()}...")

    print("\n— C.4 — Upgrade to v1.1.0.yaml via symlink only —")
    set_current_symlink("v1.1.0.yaml")

    mgr2 = PromptManager()
    mgr2.load(current_file)
    mgr2.compile()
    print(f"  Resolved file after flip: {mgr2._path}")
    print(f"  Metadata version: {mgr2._data['metadata']['version']}")

    out2 = mgr2.invoke(sample, llm_callable=simulate_llm)
    print(f"  invoke() prompt_version={out2['prompt_version']}")
    print(f"  response excerpt: {(str(out2['response']) or '')[:280].strip()}...")

    print("\n— Restore symlink to v1.0.0 for default repo state —")
    set_current_symlink("v1.0.0.yaml")
    cur_resolved = (PROMPTS_DIR / "current.yaml").resolve()
    print(f"  current.yaml now resolves to {cur_resolved.name}")


def simulate_llm(prompt_text: str) -> str:
    """A tiny simulator that responds differently when asked about orders.

    This returns a plain string (could be JSON) so callers must handle extraction.
    """
    text = (prompt_text or "").lower()
    # If the system prompt includes a version marker, use it to vary output
    if "v1.1" in text or "v1.1.0" in text:
        if "order" in text:
            return '{"status":"OK","message":"(v1.1) Order 1234: currently in transit via DHL Express"}'
        return '{"status":"OK","message":"(v1.1) Please provide an order id."}'

    # default legacy behaviour for v1.0.0
    if "order" in text:
        return '{"status":"OK","message":"Order 1234 in transit"}'
    return '{"status":"OK","message":"Please provide an order id."}'


if __name__ == "__main__":
    demo_part_c()
